"""Centralized environment-based application configuration."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ALLOWED_TEST_DB_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
SUPPORTED_DB_SCHEMES = frozenset({"postgres", "postgresql", "postgresql+psycopg"})


def normalize_database_url(value: str) -> str:
    """Normalize and validate that a database URL targets PostgreSQL."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("DATABASE_URL must not be empty.")

    if cleaned.startswith("postgres://"):
        cleaned = cleaned.replace("postgres://", "postgresql+psycopg://", 1)
    elif cleaned.startswith("postgresql://"):
        cleaned = cleaned.replace("postgresql://", "postgresql+psycopg://", 1)

    if not cleaned.startswith("postgresql+psycopg://"):
        raise ValueError(
            "DATABASE_URL must be a PostgreSQL URL (postgresql:// or postgresql+psycopg://)."
        )

    parsed = urlparse(cleaned)
    if parsed.scheme not in SUPPORTED_DB_SCHEMES or not parsed.hostname:
        raise ValueError("DATABASE_URL must be a valid PostgreSQL URL with a hostname.")

    return cleaned


def ensure_safe_test_database_url(database_url: str) -> str:
    """Reject Neon and all non-local hosts for test execution without leaking secrets."""
    normalized = normalize_database_url(database_url)
    parsed = urlparse(normalized)
    hostname = (parsed.hostname or "").lower()

    if hostname == "neon.tech" or hostname.endswith(".neon.tech") or ".neon." in hostname:
        raise ValueError(
            f"Refusing to run tests against Neon database host '{hostname}'."
        )

    if hostname not in ALLOWED_TEST_DB_HOSTS:
        raise ValueError(
            f"Refusing to run tests against non-local database host '{hostname}'. "
            "Only localhost, 127.0.0.1, and ::1 are permitted."
        )

    return normalized


def format_sanitized_db_target(database_url: str) -> str:
    """Return a credential-free description of the database target."""
    parsed = urlparse(database_url)
    host = parsed.hostname or "unknown"
    port = parsed.port or 5432
    dbname = parsed.path.lstrip("/") or "unknown"
    return f"host={host}, port={port}, database={dbname}"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "VoiceNotes API"
    app_env: Literal["development", "test", "production"] = "development"
    debug: bool = False
    database_url: str = Field(..., description="PostgreSQL connection URL")

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """Normalize and validate that DATABASE_URL targets PostgreSQL."""
        return normalize_database_url(value)

    @model_validator(mode="after")
    def validate_test_database_safety(self) -> "Settings":
        """Block remote or Neon database URLs when running in test mode."""
        if self.app_env == "test":
            ensure_safe_test_database_url(self.database_url)
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings loaded from the environment."""
    return Settings()
