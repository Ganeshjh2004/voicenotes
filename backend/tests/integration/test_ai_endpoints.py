"""Integration tests for POST /api/v1/transcriptions and POST /api/v1/notes/{id}/summary."""

import asyncio
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import io
import json
import tempfile
from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid
import wave

from fastapi.testclient import TestClient
import groq
import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
import starlette.formparsers

from app.core.config import ensure_safe_test_database_url, get_settings
from app.db.session import get_db, get_engine
from app.deps import get_stt_provider_factory, get_summarizer_provider_factory
from app.main import create_app
from app.models.note import Note
from app.services.ai.base import (
    AIProviderEmptyOutputError,
    AIProviderRateLimitError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    SummaryResult,
    TranscriptionResult,
)
from app.services.ai.groq_summarizer import GroqSummarizerProvider

TEST_JWT_SECRET = "ai-endpoints-test-jwt-secret-at-least-32-chars"


def _make_wav_bytes(duration_seconds: float, sample_rate: int = 8000) -> bytes:
    """Create a valid mono 8-bit PCM WAV entirely in memory."""
    buf = io.BytesIO()
    frame_count = int(duration_seconds * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(1)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x80" * frame_count)
    return buf.getvalue()


@pytest.fixture
def ai_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, Session, MagicMock, MagicMock], None, None]:
    """Provide a TestClient with isolated PostgreSQL transaction and mocked AI providers."""
    base_settings = get_settings()
    ensure_safe_test_database_url(base_settings.database_url)

    monkeypatch.setenv("DATABASE_URL", base_settings.database_url)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440")
    monkeypatch.setenv("MAX_AUDIO_BYTES", "5242880")
    monkeypatch.setenv("MAX_AUDIO_SECONDS", "120")
    monkeypatch.setenv("SUMMARY_MAX_OUTPUT_TOKENS", "1000")
    get_settings.cache_clear()

    engine = get_engine()
    connection = engine.connect()
    transaction = connection.begin()
    db_session = Session(bind=connection, join_transaction_mode="create_savepoint")

    mock_stt = MagicMock()
    mock_summarizer = MagicMock()

    application = create_app()
    application.dependency_overrides[get_db] = lambda: (yield db_session)
    application.dependency_overrides[get_stt_provider_factory] = lambda: (lambda: mock_stt)
    application.dependency_overrides[get_summarizer_provider_factory] = lambda: (
        lambda: mock_summarizer
    )

    try:
        with TestClient(application) as client:
            yield client, db_session, mock_stt, mock_summarizer
    finally:
        application.dependency_overrides.clear()
        db_session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()
        get_settings.cache_clear()


def _create_user_headers(client: TestClient, label: str = "ai") -> tuple[uuid.UUID, dict[str, str]]:
    email = f"{label}.{uuid.uuid4()}@example.com"
    password = "test-password-123"
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return uuid.UUID(reg.json()["id"]), {"Authorization": f"Bearer {login.json()['access_token']}"}


def _create_note(client: TestClient, headers: dict[str, str], *, title: str | None, content: str) -> dict:
    res = client.post(
        "/api/v1/notes",
        json={"title": title, "content": content},
        headers=headers,
    )
    assert res.status_code == 201
    return res.json()


# ---------------------------------------------------------------------------
# Endpoint 1: POST /api/v1/transcriptions
# ---------------------------------------------------------------------------


def test_transcription_requires_authentication(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
) -> None:
    """Unauthenticated and invalid-token transcription requests return 401."""
    client, _, mock_stt, _ = ai_client
    wav = _make_wav_bytes(1.0)

    no_auth = client.post(
        "/api/v1/transcriptions",
        files={"file": ("clip.wav", wav, "audio/wav")},
    )
    bad_auth = client.post(
        "/api/v1/transcriptions",
        files={"file": ("clip.wav", wav, "audio/wav")},
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert no_auth.status_code == 401
    assert bad_auth.status_code == 401
    assert no_auth.json()["error"]["code"] == "UNAUTHENTICATED"
    mock_stt.transcribe.assert_not_called()


def test_transcription_success_returns_contract_without_creating_note_or_files(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
) -> None:
    """Valid upload returns {'text': '...'} and does not create a note in PostgreSQL."""
    client, db_session, mock_stt, _ = ai_client
    user_id, headers = _create_user_headers(client, "stt-ok")
    mock_stt.transcribe.return_value = TranscriptionResult(
        text="Transcribed quick thought.",
        language="en",
        duration_seconds=1.5,
    )

    before_count = db_session.scalar(
        select(func.count()).select_from(Note).where(Note.user_id == user_id)
    )
    wav = _make_wav_bytes(1.5)
    response = client.post(
        "/api/v1/transcriptions",
        files={"file": ("thought.wav", wav, "audio/wav")},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {"text": "Transcribed quick thought."}
    mock_stt.transcribe.assert_called_once_with(wav, "audio/wav")

    after_count = db_session.scalar(
        select(func.count()).select_from(Note).where(Note.user_id == user_id)
    )
    assert before_count == after_count == 0


def test_transcription_validates_size_format_empty_corrupt_and_duration(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Server enforces size, MIME, container validity, and 120s duration before calling STT."""
    client, _, mock_stt, _ = ai_client
    _, headers = _create_user_headers(client, "stt-val")

    # Unsupported content type -> 415
    bad_mime = client.post(
        "/api/v1/transcriptions",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        headers=headers,
    )
    assert bad_mime.status_code == 415
    assert bad_mime.json()["error"]["code"] == "UNSUPPORTED_AUDIO_FORMAT"

    # Empty upload -> 422
    empty = client.post(
        "/api/v1/transcriptions",
        files={"file": ("empty.wav", b"", "audio/wav")},
        headers=headers,
    )
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "INVALID_AUDIO"

    # Corrupt/spoofed WAV bytes -> 422
    corrupt = client.post(
        "/api/v1/transcriptions",
        files={"file": ("fake.wav", b"not a wav file", "audio/wav")},
        headers=headers,
    )
    assert corrupt.status_code == 422
    assert corrupt.json()["error"]["code"] == "INVALID_AUDIO"

    # Server-side duration > 120s (still < 5 MB at 8kHz 8-bit mono) -> 422 AUDIO_TOO_LONG
    too_long = client.post(
        "/api/v1/transcriptions",
        files={"file": ("long.wav", _make_wav_bytes(121.0), "audio/wav")},
        headers=headers,
    )
    assert too_long.status_code == 422
    assert too_long.json()["error"]["code"] == "AUDIO_TOO_LONG"

    # Missing file field -> 422 VALIDATION_ERROR
    missing_file = client.post("/api/v1/transcriptions", headers=headers)
    assert missing_file.status_code == 422
    assert missing_file.json()["error"]["code"] == "VALIDATION_ERROR"

    # Size limit exceeded -> 413 AUDIO_TOO_LARGE
    monkeypatch.setenv("MAX_AUDIO_BYTES", "500")
    get_settings.cache_clear()
    too_large = client.post(
        "/api/v1/transcriptions",
        files={"file": ("big.wav", _make_wav_bytes(1.0), "audio/wav")},
        headers=headers,
    )
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "AUDIO_TOO_LARGE"

    mock_stt.transcribe.assert_not_called()


@pytest.mark.parametrize(
    ("side_effect", "return_value", "expected_status", "expected_code", "expected_retry"),
    [
        (AIProviderEmptyOutputError("no speech"), None, 422, "EMPTY_TRANSCRIPT", None),
        (None, TranscriptionResult(text="   \n  "), 422, "EMPTY_TRANSCRIPT", None),
        (None, TranscriptionResult(text="ok", duration_seconds=125.0), 422, "AUDIO_TOO_LONG", None),
        (AIProviderTimeoutError("timed out"), None, 504, "TRANSCRIPTION_TIMEOUT", None),
        (AIProviderRateLimitError("429", retry_after_seconds=9.1), None, 429, "AI_RATE_LIMIT_EXCEEDED", "10"),
        (AIProviderUnavailableError("503"), None, 503, "TRANSCRIPTION_UNAVAILABLE", None),
        (AIProviderResponseError("bad json"), None, 502, "TRANSCRIPTION_FAILED", None),
    ],
)
def test_transcription_maps_provider_errors_safely(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
    side_effect: Exception | None,
    return_value: TranscriptionResult | None,
    expected_status: int,
    expected_code: str,
    expected_retry: str | None,
) -> None:
    """STT provider failures map cleanly to D-025 errors without exposing internals."""
    client, _, mock_stt, _ = ai_client
    _, headers = _create_user_headers(client, "stt-err")
    if side_effect is not None:
        mock_stt.transcribe.side_effect = side_effect
    else:
        mock_stt.transcribe.return_value = return_value

    res = client.post(
        "/api/v1/transcriptions",
        files={"file": ("clip.wav", _make_wav_bytes(1.0), "audio/wav")},
        headers=headers,
    )
    assert res.status_code == expected_status
    assert res.json()["error"]["code"] == expected_code
    if expected_retry is not None:
        assert res.headers.get("retry-after") == expected_retry
    assert "bad json" not in res.text


# ---------------------------------------------------------------------------
# Endpoint 2: POST /api/v1/notes/{note_id}/summary
# ---------------------------------------------------------------------------


def test_summary_requires_authentication_and_enforces_ownership(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
) -> None:
    """Summary endpoint requires auth and returns 404 before calling AI on foreign/missing notes."""
    client, _, _, mock_summarizer = ai_client
    _, headers_a = _create_user_headers(client, "sum-a")
    _, headers_b = _create_user_headers(client, "sum-b")
    note_b = _create_note(client, headers_b, title="Private", content="User B private content")

    no_auth = client.post(f"/api/v1/notes/{note_b['id']}/summary")
    assert no_auth.status_code == 401
    assert no_auth.json()["error"]["code"] == "UNAUTHENTICATED"

    bad_uuid = client.post("/api/v1/notes/not-a-uuid/summary", headers=headers_a)
    assert bad_uuid.status_code == 422
    assert bad_uuid.json()["error"]["code"] == "VALIDATION_ERROR"

    foreign = client.post(f"/api/v1/notes/{note_b['id']}/summary", headers=headers_a)
    missing = client.post(f"/api/v1/notes/{uuid.uuid4()}/summary", headers=headers_a)
    assert foreign.status_code == 404
    assert missing.status_code == 404
    assert foreign.json() == missing.json() == {
        "error": {"code": "NOTE_NOT_FOUND", "message": "Note not found."}
    }
    mock_summarizer.summarize.assert_not_called()


def test_summary_generates_regenerates_and_preserves_content_title_and_updated_at(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
) -> None:
    """Generating/regenerating summary persists summary, clears stale, and preserves note fields."""
    client, db_session, _, mock_summarizer = ai_client
    _, headers = _create_user_headers(client, "sum-ok")
    created = _create_note(
        client,
        headers,
        title="Original Title",
        content="Detailed original note content.",
    )
    note_id = uuid.UUID(created["id"])

    # Push timestamps back and mark an old summary stale
    old_time = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
    db_note = db_session.get(Note, note_id)
    assert db_note is not None
    db_note.created_at = old_time
    db_note.updated_at = old_time
    db_note.summary = "Old stale summary"
    db_note.summary_is_stale = True
    db_note.summary_generated_at = old_time
    db_session.commit()

    mock_summarizer.summarize.return_value = SummaryResult(
        summary="  Fresh concise summary.  ",
        model="openai/gpt-oss-120b",
    )

    res = client.post(f"/api/v1/notes/{note_id}/summary", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) == {"id", "summary", "summary_is_stale", "summary_generated_at"}
    assert body["id"] == str(note_id)
    assert body["summary"] == "Fresh concise summary."
    assert body["summary_is_stale"] is False
    generated_at = datetime.fromisoformat(body["summary_generated_at"])
    assert generated_at > old_time

    db_session.expire_all()
    refreshed = db_session.get(Note, note_id)
    assert refreshed is not None
    assert refreshed.content == "Detailed original note content."
    assert refreshed.title == "Original Title"
    assert refreshed.created_at == old_time
    assert refreshed.updated_at == old_time
    assert refreshed.summary == "Fresh concise summary."
    assert refreshed.summary_is_stale is False
    mock_summarizer.summarize.assert_called_once_with("Detailed original note content.")


@pytest.mark.parametrize(
    ("side_effect", "return_value", "expected_status", "expected_code", "expected_retry"),
    [
        (AIProviderEmptyOutputError("empty"), None, 502, "SUMMARY_FAILED", None),
        (None, SummaryResult(summary="   "), 502, "SUMMARY_FAILED", None),
        (None, SummaryResult(summary="S" * 8001), 502, "SUMMARY_FAILED", None),
        (None, SimpleNamespace(summary=None), 502, "SUMMARY_FAILED", None),
        (AIProviderTimeoutError("timeout"), None, 504, "SUMMARY_TIMEOUT", None),
        (AIProviderRateLimitError("429", retry_after_seconds=7.0), None, 429, "AI_RATE_LIMIT_EXCEEDED", "7"),
        (AIProviderUnavailableError("503"), None, 503, "SUMMARY_UNAVAILABLE", None),
        (AIProviderResponseError("bad"), None, 502, "SUMMARY_FAILED", None),
    ],
)
def test_summary_failures_do_not_overwrite_existing_summary_or_stale_flag(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
    side_effect: Exception | None,
    return_value: object | None,
    expected_status: int,
    expected_code: str,
    expected_retry: str | None,
) -> None:
    """Failed summary generation leaves existing summary, stale flag, and content intact."""
    client, db_session, _, mock_summarizer = ai_client
    _, headers = _create_user_headers(client, "sum-fail")
    created = _create_note(client, headers, title="Keep", content="Original text")
    note_id = uuid.UUID(created["id"])

    db_note = db_session.get(Note, note_id)
    assert db_note is not None
    db_note.summary = "Existing summary"
    db_note.summary_is_stale = True
    db_note.summary_generated_at = datetime.now(timezone.utc) - timedelta(hours=1)
    old_gen_at = db_note.summary_generated_at
    db_session.commit()

    if side_effect is not None:
        mock_summarizer.summarize.side_effect = side_effect
    else:
        mock_summarizer.summarize.return_value = return_value

    res = client.post(f"/api/v1/notes/{note_id}/summary", headers=headers)
    assert res.status_code == expected_status
    assert res.json()["error"]["code"] == expected_code
    if expected_retry is not None:
        assert res.headers.get("retry-after") == expected_retry

    db_session.expire_all()
    after = db_session.get(Note, note_id)
    assert after is not None
    assert after.summary == "Existing summary"
    assert after.summary_is_stale is True
    assert after.summary_generated_at == old_gen_at


def test_summary_endpoint_supports_groq_model_fallback_end_to_end(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
) -> None:
    """Summary endpoint succeeds via fallback model when primary model is unavailable."""
    client, db_session, _, _ = ai_client
    _, headers = _create_user_headers(client, "sum-fallback")
    created = _create_note(client, headers, title="Plan", content="Fallback test note.")

    fake_groq_client = MagicMock()
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    fake_groq_client.chat.completions.create.side_effect = [
        groq.NotFoundError(
            "Model unavailable",
            response=httpx.Response(404, request=req),
            body={"error": {"code": "model_not_found", "message": "Model not found"}},
        ),
        SimpleNamespace(
            model="openai/gpt-oss-20b",
            choices=[SimpleNamespace(message=SimpleNamespace(content="Fallback summary text."))],
        ),
    ]
    real_adapter = GroqSummarizerProvider(
        model="openai/gpt-oss-120b",
        fallback_model="openai/gpt-oss-20b",
        client=fake_groq_client,
    )
    client.app.dependency_overrides[get_summarizer_provider_factory] = lambda: (  # type: ignore[attr-defined]
        lambda: real_adapter
    )

    res = client.post(f"/api/v1/notes/{created['id']}/summary", headers=headers)
    assert res.status_code == 200
    assert res.json()["summary"] == "Fallback summary text."
    assert res.json()["summary_is_stale"] is False
    assert fake_groq_client.chat.completions.create.call_count == 2

    db_note = db_session.get(Note, uuid.UUID(created["id"]))
    assert db_note is not None
    assert db_note.summary == "Fallback summary text."


def test_openapi_exposes_m4_endpoints_with_bearer_security(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
) -> None:
    """OpenAPI registers transcription and summary endpoints requiring Bearer auth."""
    client, _, _, _ = ai_client
    res = client.get("/openapi.json")
    assert res.status_code == 200
    paths = res.json()["paths"]
    assert "post" in paths["/api/v1/transcriptions"]
    assert "post" in paths["/api/v1/notes/{note_id}/summary"]
    assert paths["/api/v1/transcriptions"]["post"].get("security")
    assert paths["/api/v1/notes/{note_id}/summary"]["post"].get("security")


# ---------------------------------------------------------------------------
# No-disk-spooling & streaming multipart upload guard regression tests
# ---------------------------------------------------------------------------


def _make_exact_size_wav_bytes(total_bytes: int, sample_rate: int = 22050) -> bytes:
    """Create a valid 16-bit mono PCM WAV matching total_bytes (<= 120s at 5 MB)."""
    header_size = 44
    pcm_bytes = total_bytes - header_size
    assert pcm_bytes > 0 and pcm_bytes % 2 == 0
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00" * pcm_bytes)
    wav = buf.getvalue()
    assert len(wav) == total_bytes
    return wav


def _build_multipart_body(
    *,
    boundary: str,
    file_bytes: bytes,
    filename: str = "audio.wav",
    content_type: str = "audio/wav",
) -> bytes:
    return (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")


def _send_raw_asgi_multipart(
    application: object,
    *,
    body: bytes,
    boundary: str,
    headers: dict[str, str] | None = None,
    chunk_size: int = 256 * 1024,
    content_length_override: str | None = None,
    omit_content_length: bool = False,
) -> tuple[int, dict[str, object], int, int]:
    """Invoke the ASGI app directly with chunked streaming to test missing/spoofed Content-Length."""
    raw_headers: list[tuple[bytes, bytes]] = [
        (b"content-type", f"multipart/form-data; boundary={boundary}".encode("latin-1"))
    ]
    if not omit_content_length:
        cl_value = content_length_override if content_length_override is not None else str(len(body))
        raw_headers.append((b"content-length", cl_value.encode("latin-1")))
    for key, value in (headers or {}).items():
        raw_headers.append((key.lower().encode("latin-1"), value.encode("latin-1")))

    chunks = [body[i : i + chunk_size] for i in range(0, len(body), chunk_size)] or [b""]
    chunks_sent = 0
    response_status = 0
    response_body = bytearray()

    async def receive() -> dict[str, object]:
        nonlocal chunks_sent
        if chunks_sent >= len(chunks):
            return {"type": "http.request", "body": b"", "more_body": False}
        chunk = chunks[chunks_sent]
        chunks_sent += 1
        return {
            "type": "http.request",
            "body": chunk,
            "more_body": chunks_sent < len(chunks),
        }

    async def send(message: dict[str, object]) -> None:
        nonlocal response_status
        if message["type"] == "http.response.start":
            response_status = int(message["status"])  # type: ignore[arg-type]
        elif message["type"] == "http.response.body":
            response_body.extend(message.get("body", b""))  # type: ignore[arg-type]

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/transcriptions",
        "raw_path": b"/api/v1/transcriptions",
        "query_string": b"",
        "headers": raw_headers,
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }

    asyncio.run(application(scope, receive, send))  # type: ignore[misc]
    return response_status, json.loads(response_body.decode("utf-8")), chunks_sent, len(chunks)


def _forbid_disk_spooling(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail immediately if Starlette MultiPartParser or tempfile disk spooling is invoked."""

    def _fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Temporary file or Starlette MultiPartParser must never be used.")

    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", _fail)
    monkeypatch.setattr(tempfile, "TemporaryFile", _fail)
    monkeypatch.setattr(starlette.formparsers, "SpooledTemporaryFile", _fail)
    monkeypatch.setattr(starlette.formparsers.MultiPartParser, "parse", _fail)


def test_app_does_not_mutate_global_starlette_spool_max_size() -> None:
    """Creating the app must leave Starlette's global MultiPartParser.spool_max_size unchanged."""
    create_app()
    assert starlette.formparsers.MultiPartParser.spool_max_size == 1024 * 1024


def test_transcription_exact_5mb_succeeds_without_disk_spooling(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An exact 5,242,880-byte valid WAV succeeds completely in memory."""
    client, _, mock_stt, _ = ai_client
    _, headers = _create_user_headers(client, "stt-5mb")
    mock_stt.transcribe.return_value = TranscriptionResult(
        text="Exact limit transcript.",
        language="en",
        duration_seconds=118.8,
    )
    _forbid_disk_spooling(monkeypatch)

    wav_5mb = _make_exact_size_wav_bytes(5_242_880)
    res = client.post(
        "/api/v1/transcriptions",
        files={"file": ("exact.wav", wav_5mb, "audio/wav")},
        headers=headers,
    )
    assert res.status_code == 200
    assert res.json() == {"text": "Exact limit transcript."}
    mock_stt.transcribe.assert_called_once()


@pytest.mark.parametrize("extra_bytes", [1, 100, 1024 * 1024])
def test_transcription_rejects_oversized_uploads_without_disk_spooling(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
    monkeypatch: pytest.MonkeyPatch,
    extra_bytes: int,
) -> None:
    """Uploads over 5 MB (including 5 MB + 1 and 5 MB + 100) return 413 without disk spooling."""
    client, _, mock_stt, _ = ai_client
    _, headers = _create_user_headers(client, "stt-over")
    _forbid_disk_spooling(monkeypatch)

    payload = b"\x00" * (5_242_880 + extra_bytes)
    res = client.post(
        "/api/v1/transcriptions",
        files={"file": ("too_big.wav", payload, "audio/wav")},
        headers=headers,
    )
    assert res.status_code == 413
    assert res.json()["error"]["code"] == "AUDIO_TOO_LARGE"
    mock_stt.transcribe.assert_not_called()

    # Unauthenticated oversized upload must also be rejected before any disk spooling.
    unauth_res = client.post(
        "/api/v1/transcriptions",
        files={"file": ("too_big.wav", payload, "audio/wav")},
    )
    assert unauth_res.status_code == 413
    assert unauth_res.json()["error"]["code"] == "AUDIO_TOO_LARGE"


def test_transcription_rejects_chunked_and_spoofed_content_length_without_disk_spooling(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing or understated Content-Length cannot bypass the 5 MB in-memory cap."""
    client, _, mock_stt, _ = ai_client
    _, headers = _create_user_headers(client, "stt-stream")
    _forbid_disk_spooling(monkeypatch)

    boundary = "vn-test-boundary"
    body = _build_multipart_body(boundary=boundary, file_bytes=b"x" * (6 * 1024 * 1024))

    # Case 1: Content-Length omitted (streaming/chunked transfer)
    status_no_cl, payload_no_cl, sent_no_cl, total_chunks = _send_raw_asgi_multipart(
        client.app,
        body=body,
        boundary=boundary,
        headers=headers,
        omit_content_length=True,
    )
    assert status_no_cl == 413
    assert payload_no_cl["error"]["code"] == "AUDIO_TOO_LARGE"  # type: ignore[index]
    assert sent_no_cl < total_chunks

    # Case 2: Understated Content-Length header
    status_spoof, payload_spoof, sent_spoof, _ = _send_raw_asgi_multipart(
        client.app,
        body=body,
        boundary=boundary,
        headers=headers,
        content_length_override="100",
    )
    assert status_spoof == 413
    assert payload_spoof["error"]["code"] == "AUDIO_TOO_LARGE"  # type: ignore[index]
    assert sent_spoof < total_chunks

    # Case 3: Just 1 byte over 5 MB streamed without Content-Length (inside overhead gap)
    gap_body = _build_multipart_body(boundary=boundary, file_bytes=b"x" * (5_242_880 + 1))
    status_gap, payload_gap, _, _ = _send_raw_asgi_multipart(
        client.app,
        body=gap_body,
        boundary=boundary,
        headers=headers,
        omit_content_length=True,
    )
    assert status_gap == 413
    assert payload_gap["error"]["code"] == "AUDIO_TOO_LARGE"  # type: ignore[index]
    mock_stt.transcribe.assert_not_called()


def test_transcription_rejects_malformed_multipart_multi_file_and_oversized_fields(
    ai_client: tuple[TestClient, Session, MagicMock, MagicMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Multipart edge cases return D-025 400/422 errors without touching disk."""
    client, _, mock_stt, _ = ai_client
    _, headers = _create_user_headers(client, "stt-mp-edge")
    _forbid_disk_spooling(monkeypatch)

    # Missing boundary -> 400 INVALID_MULTIPART
    no_boundary = client.post(
        "/api/v1/transcriptions",
        content=b"garbage",
        headers={**headers, "Content-Type": "multipart/form-data"},
    )
    assert no_boundary.status_code == 400
    assert no_boundary.json()["error"]["code"] == "INVALID_MULTIPART"

    # Multiple file parts -> 400 INVALID_MULTIPART
    wav = _make_wav_bytes(0.5)
    multi_file = client.post(
        "/api/v1/transcriptions",
        files=[
            ("file", ("a.wav", wav, "audio/wav")),
            ("extra", ("b.wav", wav, "audio/wav")),
        ],
        headers=headers,
    )
    assert multi_file.status_code == 400
    assert multi_file.json()["error"]["code"] == "INVALID_MULTIPART"

    # Oversized non-file field (> 16 KiB) -> 400 INVALID_MULTIPART
    big_field = client.post(
        "/api/v1/transcriptions",
        files={"file": ("a.wav", wav, "audio/wav")},
        data={"note": "z" * (17 * 1024)},
        headers=headers,
    )
    assert big_field.status_code == 400
    assert big_field.json()["error"]["code"] == "INVALID_MULTIPART"

    # Non-multipart oversized body is ignored without reading and yields 422 VALIDATION_ERROR
    non_mp = client.post(
        "/api/v1/transcriptions",
        content=b"k=" + (b"v" * (6 * 1024 * 1024)),
        headers={**headers, "Content-Type": "application/x-www-form-urlencoded"},
    )
    assert non_mp.status_code == 422
    assert non_mp.json()["error"]["code"] == "VALIDATION_ERROR"

    mock_stt.transcribe.assert_not_called()
