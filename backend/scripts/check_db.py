"""Standalone PostgreSQL connectivity verification script.

Reads DATABASE_URL from the environment (or an explicitly provided --env-file),
executes SELECT 1, and prints sanitized status without exposing credentials.
"""

import argparse
import sys
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import (  # noqa: E402
    format_sanitized_db_target,
    get_settings,
    normalize_database_url,
)


def parse_args() -> argparse.Namespace:
    """Parse optional CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Verify PostgreSQL connectivity using SELECT 1."
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional path to a specific env file (e.g., .env.neon) for one-off checks.",
    )
    return parser.parse_args()


def load_database_url(env_file: Path | None) -> str:
    """Load DATABASE_URL from an explicit env file or default settings."""
    if env_file is not None:
        if not env_file.is_file():
            raise FileNotFoundError(f"Env file not found: {env_file}")
        values = dotenv_values(env_file)
        raw_url = values.get("DATABASE_URL")
        if not raw_url:
            raise ValueError(f"DATABASE_URL is not set in {env_file}")
        return normalize_database_url(raw_url)
    return get_settings().database_url


def main() -> int:
    """Run SELECT 1 against the configured PostgreSQL database."""
    args = parse_args()
    try:
        database_url = load_database_url(args.env_file)
    except Exception as exc:
        print(
            f"Database configuration error: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1

    target = format_sanitized_db_target(database_url)
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT 1")).scalar_one()
        print(f"Database connectivity OK ({target}, result={result})")
        return 0
    except SQLAlchemyError as exc:
        print(
            f"Database connectivity FAILED ({target}): {type(exc).__name__}",
            file=sys.stderr,
        )
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
