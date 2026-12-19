"""Shared FastAPI dependencies."""

from collections.abc import Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.services.ai import (
    SpeechToTextProvider,
    SummarizerProvider,
    get_stt_provider,
    get_summarizer_provider,
)
from app.services.auth_service import get_user_by_id

_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """Authenticate the current user from a JWT bearer token."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise AuthenticationError("Authentication required.")

    user_id = decode_access_token(credentials.credentials, settings)
    user = get_user_by_id(db, user_id)
    if user is None:
        raise AuthenticationError("Authentication required.")

    return user


def get_stt_provider_factory(
    settings: Settings = Depends(get_settings),
) -> Callable[[], SpeechToTextProvider]:
    """Return a lazy factory for the configured STT provider (validates uploads first)."""
    return lambda: get_stt_provider(settings)


def get_summarizer_provider_factory(
    settings: Settings = Depends(get_settings),
) -> Callable[[], SummarizerProvider]:
    """Return a lazy factory for the configured summarizer (checks note ownership first)."""
    return lambda: get_summarizer_provider(settings)


__all__ = [
    "get_current_user",
    "get_db",
    "get_stt_provider_factory",
    "get_summarizer_provider_factory",
]
