"""Centralized environment-based application configuration."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.exceptions import ConfigurationError

BACKEND_DIR = Path(__file__).resolve().parents[2]
ALLOWED_TEST_DB_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
SUPPORTED_DB_SCHEMES = frozenset({"postgres", "postgresql", "postgresql+psycopg"})
MIN_JWT_SECRET_LENGTH = 32
INSECURE_JWT_SECRETS = frozenset(
    {
        "change-me",
        "change_me",
        "changeme",
        "secret",
        "your-secret-key",
        "replace_with_at_least_32_char_random_secret",
        "dev-secret",
        "dev-secret-key",
    }
)
INSECURE_API_KEY_PLACEHOLDERS = frozenset(
    {
        "change-me",
        "change_me",
        "changeme",
        "your-api-key",
        "your-groq-api-key",
        "replace_with_your_groq_api_key",
        "gsk_replace_me",
        "placeholder",
    }
)
DEFAULT_STT_PROVIDER = "groq"
DEFAULT_SUMMARY_PROVIDER = "groq"
DEFAULT_STT_MODEL = "whisper-large-v3"
DEFAULT_SUMMARY_MODEL = "openai/gpt-oss-120b"
DEFAULT_SUMMARY_FALLBACK_MODEL = "openai/gpt-oss-20b"
DEFAULT_SUMMARY_MAX_OUTPUT_TOKENS = 1000
DEFAULT_AI_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_AUDIO_BYTES = 5_242_880
DEFAULT_MAX_AUDIO_SECONDS = 120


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
        hide_input_in_errors=True,
    )

    app_name: str = "VoiceNotes API"
    app_env: Literal["development", "test", "production"] = "development"
    debug: bool = False
    database_url: str = Field(..., description="PostgreSQL connection URL")
    jwt_secret_key: SecretStr | None = Field(
        default=None,
        description="HMAC secret key used to sign and verify JWT access tokens",
    )
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_expire_minutes: int = Field(
        default=1440,
        gt=0,
        description="JWT access token lifetime in minutes (default 24 hours)",
    )
    stt_provider: str = Field(
        default=DEFAULT_STT_PROVIDER,
        description="Speech-to-text provider identifier (default: groq)",
    )
    summary_provider: str = Field(
        default=DEFAULT_SUMMARY_PROVIDER,
        description="Summarization provider identifier (default: groq)",
    )
    groq_api_key: SecretStr | None = Field(
        default=None,
        description="Groq API credential (required when instantiating Groq adapters)",
    )
    stt_model: str = Field(
        default=DEFAULT_STT_MODEL,
        description="Speech-to-text model identifier (D-040: whisper-large-v3)",
    )
    summary_model: str = Field(
        default=DEFAULT_SUMMARY_MODEL,
        description="Primary summarization model identifier (D-039)",
    )
    summary_fallback_model: str | None = Field(
        default=DEFAULT_SUMMARY_FALLBACK_MODEL,
        description="Fallback summarization model when primary model is unavailable (D-039)",
    )
    summary_max_output_tokens: int = Field(
        default=DEFAULT_SUMMARY_MAX_OUTPUT_TOKENS,
        gt=0,
        description="Maximum completion tokens for generated summaries (D-039)",
    )
    ai_timeout_seconds: float = Field(
        default=DEFAULT_AI_TIMEOUT_SECONDS,
        gt=0,
        description="Timeout in seconds for external AI requests",
    )
    max_audio_bytes: int = Field(
        default=DEFAULT_MAX_AUDIO_BYTES,
        gt=0,
        description="Maximum accepted audio payload size in bytes (D-040: 5 MB)",
    )
    max_audio_seconds: int = Field(
        default=DEFAULT_MAX_AUDIO_SECONDS,
        gt=0,
        description="Maximum accepted audio duration in seconds (D-023/D-040: 2 minutes)",
    )

    @field_validator(
        "stt_provider",
        "summary_provider",
        "stt_model",
        "summary_model",
        mode="before",
    )
    @classmethod
    def normalize_required_ai_string(cls, value: object) -> object:
        """Strip required AI string settings and reject blank values."""
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                raise ValueError("AI provider/model setting must not be blank.")
            return cleaned
        return value

    @field_validator("summary_fallback_model", mode="before")
    @classmethod
    def normalize_optional_ai_string(cls, value: object) -> object:
        """Strip optional fallback model setting and convert blank values to None."""
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("groq_api_key", mode="after")
    @classmethod
    def validate_groq_api_key(cls, value: SecretStr | None) -> SecretStr | None:
        """Convert blank API keys to None and reject obvious placeholders."""
        if value is None:
            return None
        cleaned = value.get_secret_value().strip()
        if not cleaned:
            return None
        lowered = cleaned.lower()
        if lowered in INSECURE_API_KEY_PLACEHOLDERS or lowered.startswith("replace_with_"):
            raise ValueError(
                "GROQ_API_KEY must not use an insecure placeholder value."
            )
        return SecretStr(cleaned)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """Normalize and validate that DATABASE_URL targets PostgreSQL."""
        return normalize_database_url(value)

    @field_validator("jwt_secret_key", mode="after")
    @classmethod
    def validate_jwt_secret_key(cls, value: SecretStr | None) -> SecretStr | None:
        """Reject empty or known placeholder JWT secrets without exposing values."""
        if value is None:
            return None
        cleaned = value.get_secret_value().strip()
        if not cleaned:
            raise ValueError("JWT_SECRET_KEY must not be empty.")
        if cleaned.lower() in INSECURE_JWT_SECRETS:
            raise ValueError(
                "JWT_SECRET_KEY must not use an insecure placeholder value."
            )
        return SecretStr(cleaned)

    @model_validator(mode="after")
    def validate_environment_security(self) -> "Settings":
        """Enforce environment-specific database and secret safety rules."""
        if self.app_env == "test":
            ensure_safe_test_database_url(self.database_url)

        if self.app_env == "production":
            if not self.jwt_secret_key:
                raise ValueError("JWT_SECRET_KEY is required in production.")
            if len(self.jwt_secret_key.get_secret_value()) < MIN_JWT_SECRET_LENGTH:
                raise ValueError(
                    f"JWT_SECRET_KEY must be at least {MIN_JWT_SECRET_LENGTH} characters in production."
                )
        return self

    def require_jwt_secret(self) -> str:
        """Return the configured JWT signing secret or fail safely if unset."""
        if not self.jwt_secret_key:
            raise ConfigurationError("JWT_SECRET_KEY is not configured.")
        return self.jwt_secret_key.get_secret_value()

    def require_groq_api_key(self) -> str:
        """Return the configured Groq API key or fail safely if unset."""
        if not self.groq_api_key:
            raise ConfigurationError("GROQ_API_KEY is not configured.")
        return self.groq_api_key.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings loaded from the environment."""
    return Settings()
