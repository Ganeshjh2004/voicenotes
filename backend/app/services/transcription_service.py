"""Stateless audio transcription service (decoupled from FastAPI and persistence)."""

from collections.abc import Callable

from app.core.exceptions import AudioTooLongError, EmptyTranscriptError
from app.services.ai.base import SpeechToTextProvider
from app.services.audio_validation import validate_audio_upload


def transcribe_audio(
    *,
    audio_bytes: bytes,
    content_type: str | None,
    stt_provider_factory: Callable[[], SpeechToTextProvider],
    max_audio_bytes: int,
    max_audio_seconds: int,
) -> str:
    """Validate audio in memory and transcribe it without persisting audio or notes."""
    normalized_type, _duration = validate_audio_upload(
        audio_bytes,
        content_type,
        max_bytes=max_audio_bytes,
        max_seconds=max_audio_seconds,
    )

    provider = stt_provider_factory()
    result = provider.transcribe(audio_bytes, normalized_type)

    if result.duration_seconds is not None and result.duration_seconds > max_audio_seconds:
        raise AudioTooLongError(max_audio_seconds)

    transcript = result.text.strip() if isinstance(result.text, str) else ""
    if not transcript:
        raise EmptyTranscriptError()

    return transcript
