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


def test_settings_ai_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """AI settings use approved D-039, D-040, and 30-second timeout defaults."""
    for env_var in (
        "STT_PROVIDER",
        "SUMMARY_PROVIDER",
        "GROQ_API_KEY",
        "STT_MODEL",
        "SUMMARY_MODEL",
        "SUMMARY_FALLBACK_MODEL",
        "SUMMARY_MAX_OUTPUT_TOKENS",
        "AI_TIMEOUT_SECONDS",
        "MAX_AUDIO_BYTES",
        "MAX_AUDIO_SECONDS",
    ):
        monkeypatch.delenv(env_var, raising=False)

    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://user:pass@localhost:5432/voicenotes",
    )
    assert settings.stt_provider == "groq"
    assert settings.summary_provider == "groq"
    assert settings.groq_api_key is None
    assert settings.stt_model == "whisper-large-v3"
    assert settings.summary_model == "openai/gpt-oss-120b"
    assert settings.summary_fallback_model == "openai/gpt-oss-20b"
    assert settings.summary_max_output_tokens == 1000
    assert settings.ai_timeout_seconds == 30.0
    assert settings.max_audio_bytes == 5_242_880
    assert settings.max_audio_seconds == 120


def test_settings_loads_ai_env_vars_and_masks_groq_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Settings loads all AI env vars and masks GROQ_API_KEY in repr."""
    fake_api_key = "gsk_fake_test_key_never_real_987654"
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/voicenotes")
    monkeypatch.setenv("STT_PROVIDER", " groq ")
    monkeypatch.setenv("SUMMARY_PROVIDER", " groq ")
    monkeypatch.setenv("GROQ_API_KEY", f" {fake_api_key} ")
    monkeypatch.setenv("STT_MODEL", " whisper-large-v3-turbo ")
    monkeypatch.setenv("SUMMARY_MODEL", " openai/gpt-oss-20b ")
    monkeypatch.setenv("SUMMARY_FALLBACK_MODEL", " ")
    monkeypatch.setenv("SUMMARY_MAX_OUTPUT_TOKENS", "750")
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "15.5")
    monkeypatch.setenv("MAX_AUDIO_BYTES", "5242880")
    monkeypatch.setenv("MAX_AUDIO_SECONDS", "90")

    settings = Settings(_env_file=None)
    assert settings.stt_provider == "groq"
    assert settings.summary_provider == "groq"
    assert settings.groq_api_key is not None
    assert settings.groq_api_key.get_secret_value() == fake_api_key
    assert fake_api_key not in repr(settings)
    assert settings.stt_model == "whisper-large-v3-turbo"
    assert settings.summary_model == "openai/gpt-oss-20b"
    assert settings.summary_fallback_model is None
    assert settings.summary_max_output_tokens == 750
    assert settings.ai_timeout_seconds == 15.5
    assert settings.max_audio_bytes == 5242880
    assert settings.max_audio_seconds == 90


def test_settings_rejects_blank_required_ai_strings_and_normalizes_optional_fields() -> None:
    """Required provider/model settings reject blanks; optional key and fallback allow blank."""
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://user:pass@localhost:5432/voicenotes",
        groq_api_key="   ",
        summary_fallback_model="  ",
    )
    assert settings.groq_api_key is None
    assert settings.summary_fallback_model is None

    for field_name in ("stt_provider", "summary_provider", "stt_model", "summary_model"):
        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                database_url="postgresql+psycopg://user:pass@localhost:5432/voicenotes",
                **{field_name: "   "},  # type: ignore[arg-type]
            )


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("summary_max_output_tokens", 0),
        ("summary_max_output_tokens", -50),
        ("ai_timeout_seconds", 0),
        ("ai_timeout_seconds", -1.5),
        ("max_audio_bytes", 0),
        ("max_audio_bytes", -100),
        ("max_audio_seconds", 0),
        ("max_audio_seconds", -10),
    ],
)
def test_settings_rejects_non_positive_ai_numeric_values(
    field_name: str,
    bad_value: int | float,
) -> None:
    """Numeric AI settings must be strictly positive."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://user:pass@localhost:5432/voicenotes",
            **{field_name: bad_value},  # type: ignore[arg-type]
        )


@pytest.mark.parametrize(
    "placeholder",
    [
        "CHANGE_ME",
        "REPLACE_WITH_YOUR_GROQ_API_KEY",
        "gsk_replace_me",
    ],
)
def test_settings_rejects_placeholder_groq_api_key_without_leaking_value(
    placeholder: str,
) -> None:
    """Placeholder GROQ_API_KEY values are rejected without exposing the raw value."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://user:pass@localhost:5432/voicenotes",
            groq_api_key=placeholder,
        )
    assert placeholder not in str(exc_info.value)
    assert "input_value" not in str(exc_info.value)
