"""External AI provider interfaces, error types, and selection factories."""

from app.services.ai.base import (
    AUDIO_CONTENT_TYPE_EXTENSIONS,
    AIProviderConfigError,
    AIProviderEmptyOutputError,
    AIProviderError,
    AIProviderInvalidRequestError,
    AIProviderModelUnavailableError,
    AIProviderRateLimitError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    SpeechToTextProvider,
    SummarizerProvider,
    SummaryResult,
    TranscriptionResult,
)
from app.services.ai.factory import get_stt_provider, get_summarizer_provider

__all__ = [
    "AUDIO_CONTENT_TYPE_EXTENSIONS",
    "AIProviderConfigError",
    "AIProviderEmptyOutputError",
    "AIProviderError",
    "AIProviderInvalidRequestError",
    "AIProviderModelUnavailableError",
    "AIProviderRateLimitError",
    "AIProviderResponseError",
    "AIProviderTimeoutError",
    "AIProviderUnavailableError",
    "SpeechToTextProvider",
    "SummarizerProvider",
    "SummaryResult",
    "TranscriptionResult",
    "get_stt_provider",
    "get_summarizer_provider",
]
