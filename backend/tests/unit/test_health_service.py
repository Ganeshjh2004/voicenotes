"""Unit tests for the health check service."""

from sqlalchemy.exc import OperationalError

from app.services.health_service import check_database_health


class _HealthySession:
    def execute(self, _statement: object) -> int:
        return 1


class _FailingSession:
    def execute(self, _statement: object) -> int:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


def test_check_database_health_returns_true_when_query_succeeds() -> None:
    """Health service returns True when database query succeeds."""
    assert check_database_health(_HealthySession()) is True  # type: ignore[arg-type]


def test_check_database_health_returns_false_on_sqlalchemy_error() -> None:
    """Health service returns False without raising when SQLAlchemy fails."""
    assert check_database_health(_FailingSession()) is False  # type: ignore[arg-type]
