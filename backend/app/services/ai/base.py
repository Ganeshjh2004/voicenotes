"""Provider-independent AI interfaces, result types, and error hierarchy.

Keep this module decoupled from FastAPI, SQLAlchemy, and external provider SDKs
so application services depend only on stable contracts.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


class AIProviderError(Exception):
    """Base exception raised when an AI provider operation fails."""


class AIProviderConfigError(AIProviderError):
    """Raised when AI provider configuration or credentials are missing or invalid."""


class AIProviderTimeoutError(AIProviderError):
    """Raised when an AI provider request times out."""


class AIProviderRateLimitError(AIProviderError):
    """Raised when an AI provider rejects a request with HTTP 429 rate/quota limit."""

    def __init__(
        self,
        message: str = "AI provider rate limit exceeded.",
        *,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class AIProviderUnavailableError(AIProviderError):
    """Raised when an AI provider cannot be reached or returns transient 5xx errors."""


class AIProviderModelUnavailableError(AIProviderUnavailableError):
    """Raised when a configured primary model is unavailable or unsupported."""


class AIProviderInvalidRequestError(AIProviderError):
    """Raised for invalid inputs or permanent provider client errors (4xx)."""


# Conservative character ceiling proportional to completion tokens (never silently truncates).
CHARS_PER_TOKEN_SAFETY_FACTOR = 8

# Official Groq speech-to-text supported audio MIME types mapped to extensions.
AUDIO_CONTENT_TYPE_EXTENSIONS: dict[str, str] = {
    "audio/flac": "flac",
    "audio/x-flac": "flac",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "mp4",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/mpga": "mpga",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/webm": "webm",
}


class AIProviderResponseError(AIProviderError):
    """Raised when an AI provider returns an empty, oversized, or malformed response."""


class AIProviderEmptyOutputError(AIProviderResponseError):
    """Raised when an AI provider returns an empty or whitespace-only output."""


@dataclass(frozen=True)
class TranscriptionResult:
    """Structured output returned by a speech-to-text provider."""

    text: str
    language: str | None = None
    duration_seconds: float | None = None

    def __post_init__(self) -> None:
        if self.duration_seconds is not None and self.duration_seconds < 0:
            raise ValueError("duration_seconds must not be negative.")


@dataclass(frozen=True)
class SummaryResult:
    """Structured output returned by a summarization provider."""

    summary: str
    model: str | None = None


class SpeechToTextProvider(ABC):
    """Synchronous interface for stateless speech-to-text transcription."""

    @abstractmethod
    def transcribe(
        self,
        audio_bytes: bytes,
        content_type: str,
        language_hint: str | None = None,
    ) -> TranscriptionResult:
        """Transcribe in-memory audio bytes into text without persisting audio."""


class SummarizerProvider(ABC):
    """Synchronous interface for generating summaries from note text."""

    @abstractmethod
    def summarize(self, text: str) -> SummaryResult:
        """Generate a summary for the supplied note text."""
