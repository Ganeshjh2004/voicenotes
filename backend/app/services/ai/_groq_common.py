"""Shared Groq SDK client creation, retry policy, and error mapping.

This module isolates Groq SDK exception types and retry behavior so the rest
of the application depends only on provider-independent AI error types.
"""

from collections.abc import Callable
from typing import TypeVar

import groq

from app.services.ai.base import (
    AIProviderConfigError,
    AIProviderError,
    AIProviderInvalidRequestError,
    AIProviderModelUnavailableError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
)

T = TypeVar("T")

DEFAULT_MAX_RETRIES = 1

_MODEL_UNAVAILABLE_CODES = frozenset(
    {
        "model_not_found",
        "model_decommissioned",
        "model_not_active",
        "model_not_supported",
    }
)
_MODEL_UNAVAILABLE_MARKERS = (
    "not found",
    "does not exist",
    "decommissioned",
    "no longer supported",
    "unavailable",
)


def create_groq_client(*, api_key: str | None, timeout_seconds: float) -> groq.Groq:
    """Create a Groq client with SDK retries disabled so retry logic stays explicit."""
    cleaned_key = api_key.strip() if isinstance(api_key, str) else ""
    if not cleaned_key:
        raise AIProviderConfigError("GROQ_API_KEY is required for Groq provider.")
    return groq.Groq(
        api_key=cleaned_key,
        timeout=timeout_seconds,
        max_retries=0,
    )


def parse_retry_after(error: groq.RateLimitError) -> float | None:
    """Safely extract numeric Retry-After seconds from a 429 response header."""
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if headers is None:
        return None

    raw_value: object = None
    for key, value in headers.items():
        if str(key).lower() == "retry-after":
            raw_value = value
            break

    if raw_value is None:
        return None

    try:
        seconds = float(str(raw_value).strip())
    except ValueError:
        return None

    return seconds if seconds >= 0 else None


def is_model_unavailable_error(error: groq.APIStatusError) -> bool:
    """Return True only when a 400/404 clearly signals a model availability problem."""
    status_code = getattr(error, "status_code", None)
    if status_code not in {400, 404}:
        return False

    body = getattr(error, "body", None)
    err_code = ""
    err_message = ""
    if isinstance(body, dict):
        nested = body.get("error")
        if isinstance(nested, dict):
            err_code = str(nested.get("code", "")).strip().lower()
            err_message = str(nested.get("message", "")).strip().lower()

    if err_code in _MODEL_UNAVAILABLE_CODES:
        return True

    if status_code == 404 and "model" in err_message:
        return any(marker in err_message for marker in _MODEL_UNAVAILABLE_MARKERS)

    return False


def map_groq_error(error: Exception, *, operation: str) -> AIProviderError:
    """Convert Groq SDK exceptions into sanitized provider-independent errors."""
    if isinstance(error, groq.APITimeoutError):
        return AIProviderTimeoutError(f"{operation} request timed out.")

    if isinstance(error, groq.RateLimitError):
        return AIProviderRateLimitError(
            f"{operation} rate limit or quota exceeded.",
            retry_after_seconds=parse_retry_after(error),
        )

    if isinstance(error, groq.AuthenticationError):
        return AIProviderInvalidRequestError(f"{operation} authentication failed.")

    if isinstance(error, groq.PermissionDeniedError):
        return AIProviderInvalidRequestError(
            f"{operation} access was denied by provider."
        )

    if isinstance(error, groq.InternalServerError):
        return AIProviderUnavailableError(
            f"{operation} provider is temporarily unavailable."
        )

    if isinstance(error, groq.APIStatusError):
        if error.status_code >= 500:
            return AIProviderUnavailableError(
                f"{operation} provider is temporarily unavailable."
            )
        if is_model_unavailable_error(error):
            return AIProviderModelUnavailableError(
                f"{operation} model is unavailable."
            )
        return AIProviderInvalidRequestError(
            f"{operation} request was rejected by provider."
        )

    if isinstance(error, groq.APIConnectionError):
        return AIProviderUnavailableError(f"{operation} could not reach provider.")

    if isinstance(error, groq.GroqError):
        return AIProviderError(f"{operation} provider error.")

    return AIProviderError(f"{operation} failed unexpectedly.")


def call_with_retry(
    func: Callable[[], T],
    *,
    operation: str,
    max_retries: int = DEFAULT_MAX_RETRIES,
) -> T:
    """Invoke a Groq SDK call, retrying only timeouts and transient HTTP 5xx errors."""
    for attempt in range(max_retries + 1):
        try:
            return func()
        except groq.APITimeoutError as exc:
            if attempt < max_retries:
                continue
            raise map_groq_error(exc, operation=operation) from exc
        except groq.APIStatusError as exc:
            if exc.status_code >= 500 and attempt < max_retries:
                continue
            raise map_groq_error(exc, operation=operation) from exc
        except groq.APIConnectionError as exc:
            raise map_groq_error(exc, operation=operation) from exc
        except groq.GroqError as exc:
            raise map_groq_error(exc, operation=operation) from exc

    raise AIProviderError(f"{operation} failed after retries.")
