"""HTTP mapping for provider-independent AI exceptions (D-025 envelope)."""

import math
from typing import Literal

from app.core.exceptions import AIServiceError, AppError, EmptyTranscriptError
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


def _format_retry_after_header(retry_after_seconds: float | None) -> dict[str, str] | None:
    """Return a safe integer Retry-After header when provider supplies a valid delay."""
    if (
        retry_after_seconds is None
        or not math.isfinite(retry_after_seconds)
        or retry_after_seconds < 0
    ):
        return None
    return {"Retry-After": str(math.ceil(retry_after_seconds))}


def map_ai_provider_error(
    exc: AIProviderError,
    *,
    operation: Literal["transcription", "summary"],
) -> AppError:
    """Translate provider-independent AI exceptions to safe HTTP AppError instances."""
    is_stt = operation == "transcription"
    prefix = "TRANSCRIPTION" if is_stt else "SUMMARY"
    label = "Transcription" if is_stt else "Summary"

    if isinstance(exc, AIProviderEmptyOutputError):
        if is_stt:
            return EmptyTranscriptError()
        return AIServiceError(
            status_code=502,
            code="SUMMARY_FAILED",
            message="Summary could not be generated. Please try again.",
        )

    if isinstance(exc, AIProviderTimeoutError):
        return AIServiceError(
            status_code=504,
            code=f"{prefix}_TIMEOUT",
            message=f"{label} request timed out. Please try again.",
        )

    if isinstance(exc, AIProviderRateLimitError):
        return AIServiceError(
            status_code=429,
            code="AI_RATE_LIMIT_EXCEEDED",
            message=f"{label} service is temporarily rate-limited. Please try again later.",
            headers=_format_retry_after_header(exc.retry_after_seconds),
        )

    if isinstance(exc, AIProviderModelUnavailableError):
        return AIServiceError(
            status_code=503,
            code=f"{prefix}_UNAVAILABLE",
            message=f"{label} model is temporarily unavailable.",
        )

    if isinstance(exc, (AIProviderUnavailableError, AIProviderConfigError)):
        return AIServiceError(
            status_code=503,
            code=f"{prefix}_UNAVAILABLE",
            message=f"{label} service is temporarily unavailable.",
        )

    if isinstance(exc, (AIProviderResponseError, AIProviderInvalidRequestError)):
        return AIServiceError(
            status_code=502,
            code=f"{prefix}_FAILED",
            message=f"{label} could not be completed. Please try again.",
        )

    return AIServiceError(
        status_code=502,
        code=f"{prefix}_FAILED",
        message=f"{label} could not be completed. Please try again.",
    )
