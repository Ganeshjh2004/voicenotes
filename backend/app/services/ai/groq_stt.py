"""Groq Whisper speech-to-text provider adapter."""

from typing import Any

import groq

from app.services.ai._groq_common import (
    DEFAULT_MAX_RETRIES,
    call_with_retry,
    create_groq_client,
)
from app.services.ai.base import (
    AUDIO_CONTENT_TYPE_EXTENSIONS,
    AIProviderConfigError,
    AIProviderEmptyOutputError,
    AIProviderInvalidRequestError,
    AIProviderResponseError,
    SpeechToTextProvider,
    TranscriptionResult,
)

# Backwards-compatible alias referencing the shared MIME-type table.
CONTENT_TYPE_EXTENSIONS: dict[str, str] = AUDIO_CONTENT_TYPE_EXTENSIONS


class GroqSpeechToTextProvider(SpeechToTextProvider):
    """Synchronous Groq Whisper adapter using the transcriptions endpoint."""

    def __init__(
        self,
        *,
        model: str,
        timeout_seconds: float,
        api_key: str | None = None,
        client: groq.Groq | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
    ) -> None:
        cleaned_model = model.strip() if isinstance(model, str) else ""
        if not cleaned_model:
            raise AIProviderConfigError("STT_MODEL must be configured.")
        if timeout_seconds <= 0:
            raise AIProviderConfigError("AI_TIMEOUT_SECONDS must be positive.")

        self.model = cleaned_model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._client = (
            client
            if client is not None
            else create_groq_client(api_key=api_key, timeout_seconds=timeout_seconds)
        )

    def transcribe(
        self,
        audio_bytes: bytes,
        content_type: str,
        language_hint: str | None = None,
    ) -> TranscriptionResult:
        """Transcribe in-memory audio bytes via Groq without persisting audio."""
        if not audio_bytes:
            raise AIProviderInvalidRequestError("Audio payload must not be empty.")

        base_content_type = content_type.split(";", 1)[0].strip().lower()
        extension = CONTENT_TYPE_EXTENSIONS.get(base_content_type)
        if extension is None:
            raise AIProviderInvalidRequestError(
                f"Unsupported audio content type: '{base_content_type}'."
            )

        request_kwargs: dict[str, Any] = {
            "model": self.model,
            "file": (f"audio.{extension}", audio_bytes, base_content_type),
            "response_format": "verbose_json",
            "timeout": self.timeout_seconds,
        }
        if language_hint is not None and language_hint.strip():
            request_kwargs["language"] = language_hint.strip()

        response = call_with_retry(
            lambda: self._client.audio.transcriptions.create(**request_kwargs),
            operation="Transcription",
            max_retries=self.max_retries,
        )

        raw_text = getattr(response, "text", None)
        if not isinstance(raw_text, str):
            raise AIProviderResponseError(
                "Transcription provider returned a malformed response."
            )

        transcript = raw_text.strip()
        if not transcript:
            raise AIProviderEmptyOutputError(
                "Transcription provider returned an empty transcript."
            )

        raw_language = getattr(response, "language", None)
        language = (
            raw_language.strip()
            if isinstance(raw_language, str) and raw_language.strip()
            else None
        )

        raw_duration = getattr(response, "duration", None)
        duration_seconds: float | None = None
        if (
            isinstance(raw_duration, (int, float))
            and not isinstance(raw_duration, bool)
            and raw_duration >= 0
        ):
            duration_seconds = float(raw_duration)

        return TranscriptionResult(
            text=transcript,
            language=language,
            duration_seconds=duration_seconds,
        )
