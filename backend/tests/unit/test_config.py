"""Unit tests for centralized application configuration and test DB safety guard."""

import pytest
from pydantic import ValidationError

from app.core.config import (
    Settings,
    ensure_safe_test_database_url,
    format_sanitized_db_target,
)


def test_settings_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings should fail clearly when DATABASE_URL is missing."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_rejects_non_postgresql_url() -> None:
    """Settings should reject non-PostgreSQL connection strings."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="sqlite:///./test.db")


def test_settings_normalizes_postgresql_schemes_and_preserves_query_params() -> None:
    """Settings should normalize postgres:// and postgresql:// while preserving query params."""
    from_postgres = Settings(
        _env_file=None,
        database_url="postgres://user:pass@localhost:5432/voicenotes?sslmode=require",
    )
    from_postgresql = Settings(
        _env_file=None,
        database_url="postgresql://user:pass@localhost:5432/voicenotes",
    )

    assert (
        from_postgres.database_url
        == "postgresql+psycopg://user:pass@localhost:5432/voicenotes?sslmode=require"
    )
    assert (
        from_postgresql.database_url
        == "postgresql+psycopg://user:pass@localhost:5432/voicenotes"
    )
    assert from_postgresql.app_env == "development"
    assert from_postgresql.debug is False


@pytest.mark.parametrize(
    "local_url",
    [
        "postgresql+psycopg://user:pass@localhost:5432/voicenotes_test",
        "postgresql://user:pass@127.0.0.1:5432/voicenotes_test",
        "postgres://user:pass@[::1]:5432/voicenotes_test",
    ],
)
def test_safe_test_database_guard_allows_local_hosts(local_url: str) -> None:
    """Test DB guard should allow localhost, 127.0.0.1, and ::1."""
    normalized = ensure_safe_test_database_url(local_url)
    assert normalized.startswith("postgresql+psycopg://")


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "postgresql+psycopg://neondb_owner:super_secret_pw@ep-cool-rain-123456.us-east-2.aws.neon.tech/neondb?sslmode=require",
        "postgresql://dbuser:super_secret_pw@db.example.com:5432/voicenotes",
        "postgresql://dbuser:super_secret_pw@10.0.0.5:5432/voicenotes",
    ],
)
def test_safe_test_database_guard_rejects_neon_and_remote_hosts_without_leaking_secrets(
    unsafe_url: str,
) -> None:
    """Test DB guard must reject Neon and remote hosts without exposing credentials."""
    with pytest.raises(ValueError) as exc_info:
        ensure_safe_test_database_url(unsafe_url)

    error_text = str(exc_info.value)
    assert "super_secret_pw" not in error_text
    assert "neondb_owner" not in error_text
    assert "dbuser" not in error_text


@pytest.mark.parametrize(
    "invalid_url",
    [
        "",
        "not-a-url",
        "sqlite:///./test.db",
        "postgresql+psycopg:///no_host_db",
    ],
)
def test_safe_test_database_guard_rejects_malformed_or_unsupported_urls(
    invalid_url: str,
) -> None:
    """Test DB guard must reject malformed URLs and unsupported schemes."""
    with pytest.raises(ValueError):
        ensure_safe_test_database_url(invalid_url)


def test_settings_blocks_remote_database_when_app_env_is_test() -> None:
    """Settings with APP_ENV=test must reject Neon and remote database URLs."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            app_env="test",
            database_url="postgresql://user:top_secret_pw@ep-demo.us-east-2.aws.neon.tech/neondb",
        )
    assert "top_secret_pw" not in str(exc_info.value)


def test_format_sanitized_db_target_omits_credentials() -> None:
    """Sanitized DB target formatting must never include username or password."""
    target = format_sanitized_db_target(
        "postgresql+psycopg://myuser:my_secret_pw@ep-demo.neon.tech:5432/voicenotes"
    )
    assert target == "host=ep-demo.neon.tech, port=5432, database=voicenotes"
    assert "myuser" not in target
    assert "my_secret_pw" not in target


def test_production_settings_requires_strong_jwt_secret() -> None:
    """Production configuration must fail if JWT_SECRET_KEY is missing or too short."""
    local_db = "postgresql+psycopg://user:pass@localhost:5432/voicenotes"

    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", database_url=local_db)

    with pytest.raises(ValidationError) as short_exc:
        Settings(
            _env_file=None,
            app_env="production",
            database_url=local_db,
            jwt_secret_key="too-short-secret",
        )
    assert "too-short-secret" not in str(short_exc.value)


@pytest.mark.parametrize(
    "placeholder",
    [
        "CHANGE_ME",
        "dev-secret",
        "REPLACE_WITH_AT_LEAST_32_CHAR_RANDOM_SECRET",
    ],
)
def test_settings_rejects_insecure_placeholder_jwt_secrets(placeholder: str) -> None:
    """Known placeholder JWT secrets must be rejected in all environments."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            app_env="development",
            database_url="postgresql+psycopg://user:pass@localhost:5432/voicenotes",
            jwt_secret_key=placeholder,
        )
    assert placeholder not in str(exc_info.value)
    assert "input_value" not in str(exc_info.value)


def test_settings_auth_defaults() -> None:
    """JWT settings default to HS256 and 24-hour expiration (1440 minutes)."""
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://user:pass@localhost:5432/voicenotes",
        jwt_secret_key="valid-random-secret-with-at-least-thirty-two-chars",
    )
    assert settings.jwt_algorithm == "HS256"
    assert settings.access_token_expire_minutes == 1440
