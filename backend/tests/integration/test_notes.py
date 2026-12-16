"""Integration and user data-isolation tests for M3 Notes CRUD endpoints."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ensure_safe_test_database_url, get_settings
from app.db.session import get_db, get_engine
from app.main import create_app
from app.models.note import Note

TEST_JWT_SECRET = "notes-integration-test-jwt-secret-at-least-32-chars"


@pytest.fixture
def notes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, Session], None, None]:
    """Provide a TestClient backed by an isolated local PostgreSQL transaction."""
    base_settings = get_settings()
    ensure_safe_test_database_url(base_settings.database_url)

    monkeypatch.setenv("DATABASE_URL", base_settings.database_url)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440")
    get_settings.cache_clear()

    engine = get_engine()
    connection = engine.connect()
    transaction = connection.begin()
    db_session = Session(bind=connection, join_transaction_mode="create_savepoint")

    application = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    application.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(application) as client:
            yield client, db_session
    finally:
        application.dependency_overrides.clear()
        db_session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()
        get_settings.cache_clear()


def _create_authenticated_user(
    client: TestClient,
    label: str = "user",
) -> tuple[uuid.UUID, dict[str, str]]:
    """Register and log in a unique test user, returning (user_id, auth_headers)."""
    email = f"{label}.{uuid.uuid4()}@example.com"
    password = "test-password-123"
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert reg.status_code == 201
    user_id = uuid.UUID(reg.json()["id"])

    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    return user_id, {"Authorization": f"Bearer {token}"}


def _create_note(
    client: TestClient,
    headers: dict[str, str],
    *,
    content: str,
    title: str | None = None,
    include_title: bool = True,
) -> dict:
    """Helper to create a note via POST /api/v1/notes."""
    payload: dict[str, object] = {"content": content}
    if include_title:
        payload["title"] = title
    res = client.post("/api/v1/notes", json=payload, headers=headers)
    assert res.status_code == 201
    return res.json()


# ---------------------------------------------------------------------------
# A. Create Note Tests
# ---------------------------------------------------------------------------


def test_create_note_with_title_and_content(
    notes_client: tuple[TestClient, Session],
) -> None:
    """Creating a note with title and content returns 201 and initializes summary fields."""
    client, db_session = notes_client
    user_id, headers = _create_authenticated_user(client, "create-full")
    other_user_id, _ = _create_authenticated_user(client, "create-other")

    response = client.post(
        "/api/v1/notes",
        json={
            "title": "Project Plan",
            "content": "Finish M3 backend endpoints.",
            "user_id": str(other_user_id),  # untrusted client field must be ignored
        },
        headers=headers,
    )

    assert response.status_code == 201
    data = response.json()
    assert uuid.UUID(data["id"])
    assert data["title"] == "Project Plan"
    assert data["display_title"] == "Project Plan"
    assert data["content"] == "Finish M3 backend endpoints."
    assert data["summary"] is None
    assert data["summary_is_stale"] is False
    assert data["summary_generated_at"] is None
    assert "created_at" in data
    assert "updated_at" in data
    assert "user_id" not in data

    stored = db_session.scalar(select(Note).where(Note.id == uuid.UUID(data["id"])))
    assert stored is not None
    assert stored.user_id == user_id
    assert stored.user_id != other_user_id


def test_create_note_without_title_and_null_title_derives_display_title_only_on_read(
    notes_client: tuple[TestClient, Session],
) -> None:
    """Omitted, null, or blank titles persist as NULL and derive display_title dynamically."""
    client, db_session = notes_client
    _, headers = _create_authenticated_user(client, "create-notitle")

    omitted = client.post(
        "/api/v1/notes",
        json={"content": "First line fallback\nSecond line"},
        headers=headers,
    )
    explicit_null = client.post(
        "/api/v1/notes",
        json={"title": None, "content": "Null title note"},
        headers=headers,
    )
    blank_title = client.post(
        "/api/v1/notes",
        json={"title": "   \t ", "content": "Blank title note"},
        headers=headers,
    )

    for res, expected_display in (
        (omitted, "First line fallback"),
        (explicit_null, "Null title note"),
        (blank_title, "Blank title note"),
    ):
        assert res.status_code == 201
        body = res.json()
        assert body["title"] is None
        assert body["display_title"] == expected_display
        db_note = db_session.get(Note, uuid.UUID(body["id"]))
        assert db_note is not None
        assert db_note.title is None


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"title": "Missing content"},
        {"content": ""},
        {"content": "   \n\t  "},
        {"content": "A" * 10_001},
        {"title": "T" * 201, "content": "Valid content"},
    ],
)
def test_create_note_validation_rejects_invalid_title_and_content(
    notes_client: tuple[TestClient, Session],
    payload: dict,
) -> None:
    """Create note rejects missing, blank, or oversized content and oversized title."""
    client, _ = notes_client
    _, headers = _create_authenticated_user(client, "create-invalid")

    response = client.post("/api/v1/notes", json=payload, headers=headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_create_note_accepts_exact_length_boundaries(
    notes_client: tuple[TestClient, Session],
) -> None:
    """Exact 200-char title and 10,000-char content succeed with 201."""
    client, _ = notes_client
    _, headers = _create_authenticated_user(client, "create-bounds")

    res = client.post(
        "/api/v1/notes",
        json={"title": "T" * 200, "content": "C" * 10_000},
        headers=headers,
    )
    assert res.status_code == 201
    assert len(res.json()["title"]) == 200
    assert len(res.json()["content"]) == 10_000


# ---------------------------------------------------------------------------
# B. List Notes Tests
# ---------------------------------------------------------------------------


def test_list_notes_scoped_to_user_with_search_and_empty_query(
    notes_client: tuple[TestClient, Session],
) -> None:
    """List returns only current user's notes and searches title & content case-insensitively."""
    client, _ = notes_client
    _, headers_a = _create_authenticated_user(client, "list-a")
    _, headers_b = _create_authenticated_user(client, "list-b")

    n1 = _create_note(client, headers_a, title="Grocery List", content="Buy apples and milk")
    n2 = _create_note(client, headers_a, title="Daily Journal", content="100% focused on Meeting prep")
    n3 = _create_note(client, headers_a, include_title=False, content="Meeting notes without title")
    _create_note(client, headers_b, title="Secret B Meeting", content="User B private meeting")

    # Unfiltered list
    all_a = client.get("/api/v1/notes", headers=headers_a)
    assert all_a.status_code == 200
    body_all = all_a.json()
    assert body_all["total"] == 3
    assert body_all["limit"] == 20
    assert body_all["offset"] == 0
    assert {item["id"] for item in body_all["items"]} == {n1["id"], n2["id"], n3["id"]}

    # Empty / whitespace q behaves as unfiltered
    empty_q = client.get("/api/v1/notes?q=   ", headers=headers_a)
    assert empty_q.status_code == 200
    assert empty_q.json()["total"] == 3

    # Search by title (case-insensitive)
    title_match = client.get("/api/v1/notes?q=grocery", headers=headers_a)
    assert title_match.status_code == 200
    assert title_match.json()["total"] == 1
    assert [i["id"] for i in title_match.json()["items"]] == [n1["id"]]

    # Search by content (case-insensitive), excludes User B
    content_match = client.get("/api/v1/notes?q=MEETING", headers=headers_a)
    assert content_match.status_code == 200
    assert content_match.json()["total"] == 2
    assert {i["id"] for i in content_match.json()["items"]} == {n2["id"], n3["id"]}

    # Literal '%' wildcard is escaped properly
    percent_match = client.get("/api/v1/notes?q=100%25", headers=headers_a)
    assert percent_match.status_code == 200
    assert percent_match.json()["total"] == 1
    assert percent_match.json()["items"][0]["id"] == n2["id"]


def test_list_notes_ordering_deterministic_and_pagination(
    notes_client: tuple[TestClient, Session],
) -> None:
    """List orders by updated_at desc then id desc, and paginates accurately."""
    client, db_session = notes_client
    user_id, headers = _create_authenticated_user(client, "list-page")

    t_old = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
    t_same = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
    t_new = datetime(2026, 12, 3, 10, 0, 0, tzinfo=timezone.utc)

    id_low = uuid.UUID("00000000-0000-0000-0000-000000000001")
    id_high = uuid.UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")

    db_session.add_all(
        [
            Note(id=uuid.uuid4(), user_id=user_id, title="Oldest", content="c1", created_at=t_old, updated_at=t_old),
            Note(id=id_low, user_id=user_id, title="Tie Low", content="c2", created_at=t_same, updated_at=t_same),
            Note(id=id_high, user_id=user_id, title="Tie High", content="c3", created_at=t_same, updated_at=t_same),
            Note(id=uuid.uuid4(), user_id=user_id, title="Newest", content="c4", created_at=t_new, updated_at=t_new),
        ]
    )
    db_session.commit()

    page1 = client.get("/api/v1/notes?limit=2&offset=0", headers=headers)
    assert page1.status_code == 200
    p1 = page1.json()
    assert p1["total"] == 4
    assert p1["limit"] == 2
    assert p1["offset"] == 0
    assert [n["title"] for n in p1["items"]] == ["Newest", "Tie High"]

    page2 = client.get("/api/v1/notes?limit=2&offset=2", headers=headers)
    assert page2.status_code == 200
    p2 = page2.json()
    assert p2["total"] == 4
    assert [n["title"] for n in p2["items"]] == ["Tie Low", "Oldest"]

    # Max limit 100 works
    max_limit_res = client.get("/api/v1/notes?limit=100", headers=headers)
    assert max_limit_res.status_code == 200
    assert max_limit_res.json()["limit"] == 100


@pytest.mark.parametrize(
    "query_string",
    [
        "limit=0",
        "limit=-1",
        "limit=101",
        "offset=-1",
    ],
)
def test_list_notes_rejects_invalid_pagination_parameters(
    notes_client: tuple[TestClient, Session],
    query_string: str,
) -> None:
    """Invalid limit or offset returns 422 VALIDATION_ERROR."""
    client, _ = notes_client
    _, headers = _create_authenticated_user(client, "list-invalid")

    res = client.get(f"/api/v1/notes?{query_string}", headers=headers)
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "VALIDATION_ERROR"


# ---------------------------------------------------------------------------
# C. Get Single Note Tests & Isolation
# ---------------------------------------------------------------------------


def test_get_single_note_and_cross_user_isolation(
    notes_client: tuple[TestClient, Session],
) -> None:
    """Owner retrieves note; missing and foreign notes return identical 404."""
    client, _ = notes_client
    _, headers_a = _create_authenticated_user(client, "get-a")
    _, headers_b = _create_authenticated_user(client, "get-b")

    note_b = _create_note(
        client,
        headers_b,
        include_title=False,
        content="B first line\nB second line",
    )

    own_res = client.get(f"/api/v1/notes/{note_b['id']}", headers=headers_b)
    assert own_res.status_code == 200
    assert own_res.json()["id"] == note_b["id"]
    assert own_res.json()["title"] is None
    assert own_res.json()["display_title"] == "B first line"

    foreign_res = client.get(f"/api/v1/notes/{note_b['id']}", headers=headers_a)
    missing_res = client.get(f"/api/v1/notes/{uuid.uuid4()}", headers=headers_a)
    assert foreign_res.status_code == 404
    assert missing_res.status_code == 404
    assert foreign_res.json() == missing_res.json() == {
        "error": {
            "code": "NOTE_NOT_FOUND",
            "message": "Note not found.",
        }
    }

    bad_uuid = client.get("/api/v1/notes/not-a-uuid", headers=headers_a)
    assert bad_uuid.status_code == 422
    assert bad_uuid.json()["error"]["code"] == "VALIDATION_ERROR"


# ---------------------------------------------------------------------------
# D. Update Note Tests
# ---------------------------------------------------------------------------


def test_update_note_title_content_null_clear_and_staleness_rules(
    notes_client: tuple[TestClient, Session],
) -> None:
    """PATCH updates fields selectively, clears title on null, and tracks summary staleness."""
    client, db_session = notes_client
    _, headers = _create_authenticated_user(client, "patch-owner")

    created = _create_note(
        client,
        headers,
        title="Initial Title",
        content="Initial content line\nSecond line",
    )
    note_id = uuid.UUID(created["id"])

    # Push original timestamps slightly into the past to verify updated_at advances on change
    past = datetime.now(timezone.utc) - timedelta(minutes=10)
    db_note = db_session.get(Note, note_id)
    assert db_note is not None
    db_note.created_at = past
    db_note.updated_at = past
    db_session.commit()

    # 1. Content change without existing summary keeps summary_is_stale=False
    r1 = client.patch(
        f"/api/v1/notes/{note_id}",
        json={"content": "Updated content without summary\nLine 2"},
        headers=headers,
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["title"] == "Initial Title"  # omitted title preserved
    assert b1["content"] == "Updated content without summary\nLine 2"
    assert b1["summary_is_stale"] is False
    assert datetime.fromisoformat(b1["updated_at"]) > past

    # 2. No-op PATCH does not needlessly advance updated_at
    prev_updated_at = b1["updated_at"]
    noop = client.patch(
        f"/api/v1/notes/{note_id}",
        json={"title": "Initial Title"},
        headers=headers,
    )
    assert noop.status_code == 200
    assert noop.json()["updated_at"] == prev_updated_at

    # 3. Simulate an existing generated summary (M4)
    summary_time = datetime.now(timezone.utc) - timedelta(minutes=2)
    db_note = db_session.get(Note, note_id)
    assert db_note is not None
    db_note.summary = "Concise summary"
    db_note.summary_is_stale = False
    db_note.summary_generated_at = summary_time
    db_session.commit()

    # 4. Title-only edit must NOT mark existing summary stale
    r2 = client.patch(
        f"/api/v1/notes/{note_id}",
        json={"title": "Renamed Title"},
        headers=headers,
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["title"] == "Renamed Title"
    assert b2["summary"] == "Concise summary"
    assert b2["summary_is_stale"] is False

    # 5. Explicitly clearing title with null clears stored title and restores fallback
    r3 = client.patch(
        f"/api/v1/notes/{note_id}",
        json={"title": None},
        headers=headers,
    )
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["title"] is None
    assert b3["display_title"] == "Updated content without summary"
    assert b3["summary_is_stale"] is False

    # 6. Content edit when summary exists MUST set summary_is_stale=True
    r4 = client.patch(
        f"/api/v1/notes/{note_id}",
        json={"title": "Final Title", "content": "Modified content triggers stale"},
        headers=headers,
    )
    assert r4.status_code == 200
    b4 = r4.json()
    assert b4["title"] == "Final Title"
    assert b4["content"] == "Modified content triggers stale"
    assert b4["summary"] == "Concise summary"
    assert b4["summary_is_stale"] is True


def test_update_note_rejects_invalid_bodies_protects_fields_and_enforces_isolation(
    notes_client: tuple[TestClient, Session],
) -> None:
    """PATCH rejects empty/invalid payloads, ignores immutable fields, and returns 404 to others."""
    client, db_session = notes_client
    user_a_id, headers_a = _create_authenticated_user(client, "patch-a")
    _, headers_b = _create_authenticated_user(client, "patch-b")

    note = _create_note(client, headers_a, title="A Title", content="A Content")
    note_id = uuid.UUID(note["id"])

    # Invalid PATCH payloads
    for bad_body in (
        {},
        {"user_id": str(uuid.uuid4())},
        {"content": None},
        {"content": ""},
        {"content": "   "},
        {"content": "X" * 10_001},
        {"title": "T" * 201},
    ):
        res = client.patch(f"/api/v1/notes/{note_id}", json=bad_body, headers=headers_a)
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"

    # Attempt to overwrite protected fields alongside a valid title update
    protected_attempt = client.patch(
        f"/api/v1/notes/{note_id}",
        json={
            "id": str(uuid.uuid4()),
            "user_id": str(uuid.uuid4()),
            "summary": "Forged summary",
            "summary_is_stale": True,
            "summary_generated_at": "2020-01-01T00:00:00Z",
            "created_at": "2020-01-01T00:00:00Z",
            "title": "Legit Title",
        },
        headers=headers_a,
    )
    assert protected_attempt.status_code == 200
    body = protected_attempt.json()
    assert body["id"] == str(note_id)
    assert body["title"] == "Legit Title"
    assert body["summary"] is None
    assert body["summary_is_stale"] is False
    assert body["summary_generated_at"] is None
    assert body["created_at"] == note["created_at"]

    db_note = db_session.get(Note, note_id)
    assert db_note is not None
    assert db_note.user_id == user_a_id

    # User B cannot update User A's note
    foreign_patch = client.patch(
        f"/api/v1/notes/{note_id}",
        json={"title": "Hacked"},
        headers=headers_b,
    )
    missing_patch = client.patch(
        f"/api/v1/notes/{uuid.uuid4()}",
        json={"title": "Missing"},
        headers=headers_b,
    )
    assert foreign_patch.status_code == 404
    assert missing_patch.status_code == 404
    assert foreign_patch.json() == missing_patch.json()

    db_session.refresh(db_note)
    assert db_note.title == "Legit Title"


# ---------------------------------------------------------------------------
# E. Delete Note Tests
# ---------------------------------------------------------------------------


def test_delete_note_hard_delete_and_isolation(
    notes_client: tuple[TestClient, Session],
) -> None:
    """DELETE hard-deletes owned notes with 204 empty body and returns 404 to other users."""
    client, db_session = notes_client
    _, headers_a = _create_authenticated_user(client, "del-a")
    _, headers_b = _create_authenticated_user(client, "del-b")

    note = _create_note(client, headers_a, title="To Delete", content="Ephemeral")
    note_id = uuid.UUID(note["id"])

    # User B cannot delete User A's note
    foreign_del = client.delete(f"/api/v1/notes/{note_id}", headers=headers_b)
    missing_del = client.delete(f"/api/v1/notes/{uuid.uuid4()}", headers=headers_b)
    assert foreign_del.status_code == 404
    assert missing_del.status_code == 404
    assert foreign_del.json() == missing_del.json()
    assert db_session.get(Note, note_id) is not None

    # Owner hard-deletes note
    own_del = client.delete(f"/api/v1/notes/{note_id}", headers=headers_a)
    assert own_del.status_code == 204
    assert own_del.content == b""

    # Permanently gone from DB and subsequent GET/DELETE return 404
    db_session.expire_all()
    assert db_session.get(Note, note_id) is None
    assert client.get(f"/api/v1/notes/{note_id}", headers=headers_a).status_code == 404
    assert client.delete(f"/api/v1/notes/{note_id}", headers=headers_a).status_code == 404


# ---------------------------------------------------------------------------
# F. Authentication & OpenAPI Regression Tests
# ---------------------------------------------------------------------------


def test_all_note_endpoints_require_authentication(
    notes_client: tuple[TestClient, Session],
) -> None:
    """Every note endpoint rejects missing or invalid bearer tokens with 401."""
    client, _ = notes_client
    sample_id = uuid.uuid4()

    requests = [
        ("POST", "/api/v1/notes", {"content": "Unauthenticated"}),
        ("GET", "/api/v1/notes", None),
        ("GET", f"/api/v1/notes/{sample_id}", None),
        ("PATCH", f"/api/v1/notes/{sample_id}", {"title": "Unauthenticated"}),
        ("DELETE", f"/api/v1/notes/{sample_id}", None),
    ]

    for method, path, body in requests:
        no_auth = client.request(method, path, json=body)
        bad_auth = client.request(
            method,
            path,
            json=body,
            headers={"Authorization": "Bearer invalid.jwt.token"},
        )
        assert no_auth.status_code == 401
        assert bad_auth.status_code == 401
        assert no_auth.json()["error"]["code"] == "UNAUTHENTICATED"
        assert bad_auth.json()["error"]["code"] == "UNAUTHENTICATED"


def test_openapi_schema_registers_all_five_note_endpoints_with_auth(
    notes_client: tuple[TestClient, Session],
) -> None:
    """OpenAPI schema exposes all five note CRUD routes protected by HTTPBearer."""
    client, _ = notes_client
    res = client.get("/openapi.json")
    assert res.status_code == 200

    paths = res.json()["paths"]
    assert set(paths["/api/v1/notes"].keys()) >= {"get", "post"}
    assert set(paths["/api/v1/notes/{note_id}"].keys()) >= {"get", "patch", "delete"}

    for method in ("get", "post"):
        assert paths["/api/v1/notes"][method].get("security")
    for method in ("get", "patch", "delete"):
        assert paths["/api/v1/notes/{note_id}"][method].get("security")
