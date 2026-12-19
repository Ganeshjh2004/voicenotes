"""Provider selection factories for speech-to-text and summarization."""

from app.core.config import Settings
from app.services.ai.base import (
    AIProviderConfigError,
    SpeechToTextProvider,
    SummarizerProvider,
)


def get_stt_provider(settings: Settings) -> SpeechToTextProvider:
    """Instantiate the configured speech-to-text provider lazily."""
    provider_name = settings.stt_provider.strip().lower()
    if provider_name == "groq":
        if not settings.groq_api_key:
            raise AIProviderConfigError(
                "GROQ_API_KEY is required when STT_PROVIDER is 'groq'."
            )
        from app.services.ai.groq_stt import GroqSpeechToTextProvider

        return GroqSpeechToTextProvider(
            api_key=settings.groq_api_key.get_secret_value(),
            model=settings.stt_model,
            timeout_seconds=settings.ai_timeout_seconds,
        )

    raise AIProviderConfigError(f"Unsupported STT provider: '{provider_name}'.")


def get_summarizer_provider(settings: Settings) -> SummarizerProvider:
    """Instantiate the configured summarization provider lazily."""
    provider_name = settings.summary_provider.strip().lower()
    if provider_name == "groq":
        if not settings.groq_api_key:
            raise AIProviderConfigError(
                "GROQ_API_KEY is required when SUMMARY_PROVIDER is 'groq'."
            )
        from app.services.ai.groq_summarizer import GroqSummarizerProvider

        return GroqSummarizerProvider(
            api_key=settings.groq_api_key.get_secret_value(),
            model=settings.summary_model,
            fallback_model=settings.summary_fallback_model,
            max_output_tokens=settings.summary_max_output_tokens,
            timeout_seconds=settings.ai_timeout_seconds,
        )

    raise AIProviderConfigError(
        f"Unsupported summarization provider: '{provider_name}'."
    )
