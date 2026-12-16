"""Password hashing (Argon2id) and JWT access token utilities."""

from datetime import datetime, timedelta, timezone
from functools import lru_cache
import uuid

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
import jwt

from app.core.config import Settings
from app.core.exceptions import AuthenticationError

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

_password_hasher = PasswordHasher(type=Type.ID)


def hash_password(password: str) -> str:
    """Validate approved password length and return an Argon2id hash."""
    if not isinstance(password, str) or not (
        MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH
    ):
        raise ValueError(
            f"Password must be between {MIN_PASSWORD_LENGTH} and {MAX_PASSWORD_LENGTH} characters."
        )
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash safely."""
    if (
        not isinstance(plain_password, str)
        or not plain_password
        or len(plain_password) > MAX_PASSWORD_LENGTH
        or not isinstance(password_hash, str)
        or not password_hash
    ):
        return False

    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


@lru_cache(maxsize=1)
def _get_dummy_password_hash() -> str:
    """Generate a single Argon2id dummy hash for constant-work unknown-user checks."""
    return _password_hasher.hash("timing-protection-dummy-password")


def verify_dummy_password(plain_password: str) -> None:
    """Perform a dummy Argon2id verification to mitigate user enumeration timing leaks."""
    verify_password(plain_password, _get_dummy_password_hash())


def create_access_token(
    *,
    user_id: uuid.UUID,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a signed JWT access token and return (token, expires_in_seconds)."""
    secret = settings.require_jwt_secret()
    now = datetime.now(timezone.utc)
    lifetime = (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    expires_at = now + lifetime
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)
    expires_in = max(int(lifetime.total_seconds()), 0)
    return token, expires_in


def decode_access_token(token: str, settings: Settings) -> uuid.UUID:
    """Validate JWT signature, expiration, and subject UUID, returning user_id."""
    if not isinstance(token, str) or not token.strip():
        raise AuthenticationError("Invalid or expired authentication token.")

    secret = settings.require_jwt_secret()
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
        subject = payload.get("sub")
        if not isinstance(subject, str):
            raise AuthenticationError("Invalid or expired authentication token.")
        return uuid.UUID(subject)
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        raise AuthenticationError("Invalid or expired authentication token.") from exc
