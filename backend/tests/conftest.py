"""Pytest session configuration and remote/Neon database safety guard."""

import os
from pathlib import Path

import pytest
from dotenv import dotenv_values

from app.core.config import ensure_safe_test_database_url

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def enforce_safe_test_database() -> None:
    """Prevent any test session from targeting Neon or a non-local database."""
    for env_var in ("DATABASE_URL", "TEST_DATABASE_URL"):
        raw_url = os.environ.get(env_var)
        if raw_url:
            ensure_safe_test_database_url(raw_url)

    env_file = BACKEND_DIR / ".env"
    if not os.environ.get("DATABASE_URL") and env_file.is_file():
        file_values = dotenv_values(env_file)
        file_db_url = file_values.get("DATABASE_URL")
        if file_db_url:
            ensure_safe_test_database_url(file_db_url)
