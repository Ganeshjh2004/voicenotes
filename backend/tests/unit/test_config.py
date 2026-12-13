"""Unit tests for centralized application configuration."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings should fail clearly when DATABASE_URL is missing."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_rejects_non_postgresql_url() -> None:
    """Settings should reject non-PostgreSQL connection strings."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="sqlite:///./test.db")


def test_settings_normalizes_postgresql_schemes() -> None:
    """Settings should normalize postgres:// and postgresql:// to psycopg driver."""
    from_postgres = Settings(
        _env_file=None,
        database_url="postgres://user:pass@localhost:5432/voicenotes",
    )
    from_postgresql = Settings(
        _env_file=None,
        database_url="postgresql://user:pass@localhost:5432/voicenotes",
    )

    assert from_postgres.database_url == "postgresql+psycopg://user:pass@localhost:5432/voicenotes"
    assert from_postgresql.database_url == "postgresql+psycopg://user:pass@localhost:5432/voicenotes"
    assert from_postgresql.app_env == "development"
    assert from_postgresql.debug is False
