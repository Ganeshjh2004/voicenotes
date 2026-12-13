"""Integration tests for the /health endpoint and DB session lifecycle."""

from collections.abc import Generator
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.db.session import get_db, get_engine, get_session_factory
from app.main import create_app


@pytest.fixture
def isolated_app(monkeypatch: pytest.MonkeyPatch):
    """Create a FastAPI app with test env config and cleared caches."""
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://testuser:testpass@localhost:5432/voicenotes_test",
    )
    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()

    application = create_app()
    yield application

    application.dependency_overrides.clear()
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()


def test_health_endpoint_returns_200_when_database_is_connected(
    isolated_app,
) -> None:
    """GET /health returns 200 and expected contract without authentication."""

    def override_get_db() -> Generator[MagicMock, None, None]:
        session = MagicMock()
        session.execute.return_value = 1
        yield session

    isolated_app.dependency_overrides[get_db] = override_get_db

    with TestClient(isolated_app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "database": "connected",
    }


def test_health_endpoint_returns_503_without_exposing_internal_errors(
    isolated_app,
) -> None:
    """GET /health returns 503 error envelope and never leaks credentials or exceptions."""

    def override_failing_db() -> Generator[MagicMock, None, None]:
        session = MagicMock()
        session.execute.side_effect = OperationalError(
            "SELECT 1",
            {},
            Exception("password authentication failed for secret_db_password"),
        )
        yield session

    isolated_app.dependency_overrides[get_db] = override_failing_db

    with TestClient(isolated_app) as client:
        response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "DATABASE_UNAVAILABLE",
            "message": "Database is unavailable.",
        }
    }
    assert "secret_db_password" not in response.text
    assert "OperationalError" not in response.text


def test_get_db_closes_session_after_use(monkeypatch: pytest.MonkeyPatch) -> None:
    """Database session dependency always closes the created session."""
    fake_session = MagicMock()
    fake_factory = MagicMock(return_value=fake_session)
    monkeypatch.setattr("app.db.session.get_session_factory", lambda: fake_factory)

    generator = get_db()
    yielded = next(generator)
    assert yielded is fake_session

    with pytest.raises(StopIteration):
        next(generator)

    fake_session.close.assert_called_once()
