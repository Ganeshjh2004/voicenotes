"""Unit tests for Argon2id password hashing and JWT access tokens."""

from datetime import datetime, timedelta, timezone
import uuid

import jwt
import pytest

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, ConfigurationError
from app.core.security import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

TEST_DB_URL = "postgresql+psycopg://testuser:testpass@localhost:5432/voicenotes_test"
TEST_JWT_SECRET = "test-only-jwt-secret-key-at-least-32-characters"


def _make_settings(**overrides: object) -> Settings:
    params: dict[str, object] = {
        "_env_file": None,
        "app_env": "test",
        "database_url": TEST_DB_URL,
        "jwt_secret_key": TEST_JWT_SECRET,
        "jwt_algorithm": "HS256",
        "access_token_expire_minutes": 1440,
    }
    params.update(overrides)
    return Settings(**params)  # type: ignore[arg-type]


def test_hash_and_verify_password_uses_argon2id() -> None:
    """Passwords are hashed with Argon2id and verified securely."""
    raw = "correct-horse-battery-staple"
    hashed = hash_password(raw)

    assert hashed != raw
    assert hashed.startswith("$argon2id$")
    assert verify_password(raw, hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_password_length_boundaries_and_no_composition_rules() -> None:
    """Passwords enforce 8-128 chars without arbitrary composition rules."""
    min_pw = "a" * MIN_PASSWORD_LENGTH
    digits_pw = "12345678"
    max_pw = "x" * MAX_PASSWORD_LENGTH

    assert verify_password(min_pw, hash_password(min_pw)) is True
    assert verify_password(digits_pw, hash_password(digits_pw)) is True
    assert verify_password(max_pw, hash_password(max_pw)) is True

    with pytest.raises(ValueError):
        hash_password("a" * (MIN_PASSWORD_LENGTH - 1))

    with pytest.raises(ValueError):
        hash_password("a" * (MAX_PASSWORD_LENGTH + 1))


def test_verify_password_handles_corrupt_and_empty_inputs_safely() -> None:
    """Invalid hashes or empty inputs return False without raising."""
    assert verify_password("valid-length-pw", "not-an-argon2-hash") is False
    assert verify_password("", "$argon2id$v=19$m=65536,t=3,p=4$invalid$invalid") is False
    assert verify_password("x" * (MAX_PASSWORD_LENGTH + 1), "$argon2id$invalid") is False
    assert verify_password("valid-length-pw", "") is False


def test_create_and_decode_access_token_round_trip() -> None:
    """JWT contains sub, iat, exp, uses configurable lifetime, and validates cleanly."""
    settings = _make_settings(access_token_expire_minutes=1440)
    user_id = uuid.uuid4()

    token, expires_in = create_access_token(user_id=user_id, settings=settings)

    assert expires_in == 86400
    assert decode_access_token(token, settings) == user_id

    claims = jwt.decode(token, TEST_JWT_SECRET, algorithms=["HS256"])
    assert claims["sub"] == str(user_id)
    assert "iat" in claims
    assert "exp" in claims
    assert claims["exp"] - claims["iat"] == 86400


def test_create_access_token_respects_custom_expiration() -> None:
    """Configurable access token expiration changes expires_in and exp claim."""
    settings = _make_settings(access_token_expire_minutes=60)
    token, expires_in = create_access_token(user_id=uuid.uuid4(), settings=settings)
    assert expires_in == 3600

    claims = jwt.decode(token, TEST_JWT_SECRET, algorithms=["HS256"])
    assert claims["exp"] - claims["iat"] == 3600


def test_decode_access_token_rejects_expired_token() -> None:
    """Expired JWT tokens must be rejected."""
    settings = _make_settings()
    token, _ = create_access_token(
        user_id=uuid.uuid4(),
        settings=settings,
        expires_delta=timedelta(seconds=-5),
    )

    with pytest.raises(AuthenticationError):
        decode_access_token(token, settings)


def test_decode_access_token_rejects_invalid_signature() -> None:
    """Tokens signed with a different secret must be rejected."""
    issuer_settings = _make_settings(jwt_secret_key=TEST_JWT_SECRET)
    verifier_settings = _make_settings(
        jwt_secret_key="a-completely-different-jwt-secret-at-least-32-chars"
    )
    token, _ = create_access_token(user_id=uuid.uuid4(), settings=issuer_settings)

    with pytest.raises(AuthenticationError):
        decode_access_token(token, verifier_settings)


@pytest.mark.parametrize("bad_token", ["", "   ", "not-a-jwt", "a.b.c"])
def test_decode_access_token_rejects_malformed_tokens(bad_token: str) -> None:
    """Malformed or blank token strings must be rejected."""
    settings = _make_settings()
    with pytest.raises(AuthenticationError):
        decode_access_token(bad_token, settings)


def test_decode_access_token_rejects_missing_or_invalid_subject() -> None:
    """Tokens missing sub or with non-UUID sub must be rejected."""
    settings = _make_settings()
    now = datetime.now(timezone.utc)

    no_sub_token = jwt.encode(
        {"iat": int(now.timestamp()), "exp": int((now + timedelta(minutes=10)).timestamp())},
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    bad_sub_token = jwt.encode(
        {
            "sub": "not-a-uuid",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )

    with pytest.raises(AuthenticationError):
        decode_access_token(no_sub_token, settings)

    with pytest.raises(AuthenticationError):
        decode_access_token(bad_sub_token, settings)


def test_jwt_operations_fail_safely_when_secret_is_missing() -> None:
    """Missing JWT_SECRET_KEY raises ConfigurationError without leaking values."""
    settings = _make_settings(jwt_secret_key=None)
    with pytest.raises(ConfigurationError):
        create_access_token(user_id=uuid.uuid4(), settings=settings)

    with pytest.raises(ConfigurationError):
        decode_access_token("some.jwt.token", settings)
