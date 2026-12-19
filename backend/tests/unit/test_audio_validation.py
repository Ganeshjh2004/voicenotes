"""Unit tests for in-memory audio validation, duration parsing, and AI error mapping."""

import io
import struct
import wave

import pytest

from app.core.exceptions import (
    AudioTooLongError,
    AudioTooLargeError,
    EmptyTranscriptError,
    InvalidAudioError,
    UnsupportedAudioFormatError,
)
from app.routers._ai_errors import map_ai_provider_error
from app.services.ai.base import (
    AIProviderConfigError,
    AIProviderEmptyOutputError,
    AIProviderError,
    AIProviderInvalidRequestError,
    AIProviderModelUnavailableError,
    AIProviderRateLimitError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
)
from app.services.audio_validation import validate_audio_upload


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


def _ebml_element(element_id: bytes, payload: bytes) -> bytes:
    """Encode an EBML element with a 4-byte or 1-byte known size VINT."""
    length = len(payload)
    if length < 0x7F:
        size_bytes = bytes([0x80 | length])
    else:
        size_bytes = struct.pack(">I", length | 0x10000000)
    return element_id + size_bytes + payload


def _make_webm_with_info_duration(duration_ms: float) -> bytes:
    """Build a minimal WebM/EBML payload containing Info->TimestampScale and Duration."""
    header = _ebml_element(b"\x1a\x45\xdf\xa3", b"\x42\x82\x84webm")
    ts_scale = _ebml_element(b"\x2a\xd7\xb1", (1_000_000).to_bytes(4, "big"))
    duration = _ebml_element(b"\x44\x89", struct.pack(">d", duration_ms))
    info = _ebml_element(b"\x15\x49\xa9\x66", ts_scale + duration)
    segment = _ebml_element(b"\x18\x53\x80\x67", info)
    return header + segment


def _make_streaming_webm_clusters(cluster_timestamp_ms: int, block_rel_ms: int) -> bytes:
    """Build a streaming WebM (unknown Segment/Cluster sizes, no Info->Duration)."""
    header = _ebml_element(b"\x1a\x45\xdf\xa3", b"\x42\x82\x84webm")
    ts_scale = _ebml_element(b"\x2a\xd7\xb1", (1_000_000).to_bytes(4, "big"))
    info = _ebml_element(b"\x15\x49\xa9\x66", ts_scale)
    cluster_ts = _ebml_element(b"\xe7", cluster_timestamp_ms.to_bytes(4, "big"))
    # Track 1 VINT (0x81) + signed int16 relative timestamp + flags + payload
    simple_block = _ebml_element(
        b"\xa3",
        b"\x81" + struct.pack(">h", block_rel_ms) + b"\x80\x00",
    )
    # Unknown-size Segment (0x01FFFFFFFFFFFFFF) and Cluster
    unknown_size = b"\x01\xff\xff\xff\xff\xff\xff\xff"
    return header + b"\x18\x53\x80\x67" + unknown_size + info + b"\x1f\x43\xb6\x75" + unknown_size + cluster_ts + simple_block


def test_validate_audio_upload_accepts_valid_wav_and_strips_mime_params() -> None:
    """Valid WAV audio passes validation and reports accurate duration."""
    wav_bytes = _make_wav_bytes(1.5)
    mime, duration = validate_audio_upload(
        wav_bytes,
        "audio/wav; codecs=pcm",
        max_bytes=5_242_880,
        max_seconds=120,
    )
    assert mime == "audio/wav"
    assert abs(duration - 1.5) < 0.05


def test_validate_audio_upload_parses_webm_info_and_streaming_clusters() -> None:
    """WebM validator handles both Info->Duration and streaming MediaRecorder clusters."""
    webm_info = _make_webm_with_info_duration(12_500.0)
    mime, duration = validate_audio_upload(
        webm_info,
        "audio/webm; codecs=opus",
        max_bytes=5_242_880,
        max_seconds=120,
    )
    assert mime == "audio/webm"
    assert abs(duration - 12.5) < 0.01

    webm_stream = _make_streaming_webm_clusters(15_000, 250)
    mime2, duration2 = validate_audio_upload(
        webm_stream,
        "audio/webm",
        max_bytes=5_242_880,
        max_seconds=120,
    )
    assert mime2 == "audio/webm"
    assert abs(duration2 - 15.25) < 0.01

    webm_too_long = _make_streaming_webm_clusters(121_000, 0)
    with pytest.raises(AudioTooLongError):
        validate_audio_upload(
            webm_too_long,
            "audio/webm",
            max_bytes=5_242_880,
            max_seconds=120,
        )


def test_validate_audio_upload_rejects_bad_format_size_corrupt_and_duration() -> None:
    """Validator enforces MIME, non-empty, byte limit, container validity, and duration."""
    with pytest.raises(UnsupportedAudioFormatError):
        validate_audio_upload(b"data", "text/plain", max_bytes=1000, max_seconds=120)

    with pytest.raises(InvalidAudioError):
        validate_audio_upload(b"", "audio/wav", max_bytes=1000, max_seconds=120)

    with pytest.raises(AudioTooLargeError):
        validate_audio_upload(_make_wav_bytes(1.0), "audio/wav", max_bytes=100, max_seconds=120)

    with pytest.raises(InvalidAudioError):
        validate_audio_upload(b"not really a wav file", "audio/wav", max_bytes=1000, max_seconds=120)

    with pytest.raises(InvalidAudioError):
        validate_audio_upload(b"not really webm", "audio/webm", max_bytes=1000, max_seconds=120)

    with pytest.raises(AudioTooLongError):
        validate_audio_upload(
            _make_wav_bytes(121.0),
            "audio/wav",
            max_bytes=5_242_880,
            max_seconds=120,
        )


@pytest.mark.parametrize(
    ("exc", "operation", "expected_status", "expected_code", "expected_retry"),
    [
        (AIProviderEmptyOutputError("empty"), "transcription", 422, "EMPTY_TRANSCRIPT", None),
        (AIProviderEmptyOutputError("empty"), "summary", 502, "SUMMARY_FAILED", None),
        (AIProviderTimeoutError("timed out"), "transcription", 504, "TRANSCRIPTION_TIMEOUT", None),
        (AIProviderTimeoutError("timed out"), "summary", 504, "SUMMARY_TIMEOUT", None),
        (AIProviderRateLimitError("limited", retry_after_seconds=4.2), "transcription", 429, "AI_RATE_LIMIT_EXCEEDED", "5"),
        (AIProviderRateLimitError("limited", retry_after_seconds=None), "summary", 429, "AI_RATE_LIMIT_EXCEEDED", None),
        (AIProviderModelUnavailableError("gone"), "summary", 503, "SUMMARY_UNAVAILABLE", None),
        (AIProviderUnavailableError("down"), "transcription", 503, "TRANSCRIPTION_UNAVAILABLE", None),
        (AIProviderConfigError("no key"), "summary", 503, "SUMMARY_UNAVAILABLE", None),
        (AIProviderResponseError("bad"), "transcription", 502, "TRANSCRIPTION_FAILED", None),
        (AIProviderInvalidRequestError("bad"), "summary", 502, "SUMMARY_FAILED", None),
        (AIProviderError("other"), "transcription", 502, "TRANSCRIPTION_FAILED", None),
    ],
)
def test_map_ai_provider_error_codes_statuses_and_retry_after(
    exc: AIProviderError,
    operation: str,
    expected_status: int,
    expected_code: str,
    expected_retry: str | None,
) -> None:
    """Every AIProviderError maps to a safe HTTP status, error code, and optional Retry-After."""
    mapped = map_ai_provider_error(exc, operation=operation)  # type: ignore[arg-type]
    assert mapped.status_code == expected_status
    assert mapped.code == expected_code
    if expected_retry is not None:
        assert mapped.headers == {"Retry-After": expected_retry}
    else:
        assert mapped.headers is None
    if isinstance(mapped, EmptyTranscriptError):
        assert mapped.status_code == 422
