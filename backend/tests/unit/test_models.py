"""Unit tests for User and Note SQLAlchemy model definitions."""

from sqlalchemy import CheckConstraint, DateTime, inspect
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from app.models import Note, User


def test_user_model_schema_definition() -> None:
    """User model matches approved M1 columns, types, and constraints."""
    mapper = inspect(User)
    table = mapper.local_table
    assert User.__tablename__ == "users"

    columns = {col.name: col for col in table.columns}
    assert set(columns.keys()) == {"id", "email", "password_hash", "created_at"}

    assert isinstance(columns["id"].type, PG_UUID)
    assert columns["id"].primary_key is True

    assert columns["email"].nullable is False
    assert columns["email"].unique is True

    check_names = {
        c.name for c in table.constraints if isinstance(c, CheckConstraint)
    }
    assert "ck_users_email_lowercase" in check_names

    assert columns["password_hash"].nullable is False

    assert isinstance(columns["created_at"].type, DateTime)
    assert columns["created_at"].type.timezone is True
    assert columns["created_at"].nullable is False


def test_user_email_normalization_on_init_and_update() -> None:
    """User model strips surrounding whitespace and lowercases email on assignment."""
    upper_user = User(email="USER@EXAMPLE.COM", password_hash="hash")
    assert upper_user.email == "user@example.com"

    mixed_user = User(email="  Mixed.Case@Example.COM \n", password_hash="hash")
    assert mixed_user.email == "mixed.case@example.com"

    mixed_user.email = "  Updated.Email@Example.ORG\t"
    assert mixed_user.email == "updated.email@example.org"


def test_note_model_schema_definition() -> None:
    """Note model matches approved M1 columns, FK cascade, and index."""
    mapper = inspect(Note)
    table = mapper.local_table
    assert Note.__tablename__ == "notes"

    columns = {col.name: col for col in table.columns}
    assert set(columns.keys()) == {
        "id",
        "user_id",
        "title",
        "content",
        "summary",
        "summary_is_stale",
        "summary_generated_at",
        "created_at",
        "updated_at",
    }

    assert isinstance(columns["id"].type, PG_UUID)
    assert columns["id"].primary_key is True

    assert isinstance(columns["user_id"].type, PG_UUID)
    assert columns["user_id"].nullable is False
    fks = list(columns["user_id"].foreign_keys)
    assert len(fks) == 1
    assert fks[0].column.table.name == "users"
    assert fks[0].column.name == "id"
    assert fks[0].ondelete == "CASCADE"

    assert columns["title"].nullable is True
    assert columns["title"].type.length == 200
    assert columns["content"].nullable is False
    assert columns["summary"].nullable is True
    assert columns["summary_is_stale"].nullable is False
    assert columns["summary_is_stale"].default.arg is False

    for ts_col, expected_nullable in (
        ("summary_generated_at", True),
        ("created_at", False),
        ("updated_at", False),
    ):
        assert isinstance(columns[ts_col].type, DateTime)
        assert columns[ts_col].type.timezone is True
        assert columns[ts_col].nullable is expected_nullable

    index_map = {idx.name: [c.name for c in idx.columns] for idx in table.indexes}
    assert index_map.get("ix_notes_user_id_updated_at") == ["user_id", "updated_at"]
