"""Integration tests for M1 PostgreSQL models, constraints, cascade, and migrations."""

from collections.abc import Generator
from datetime import timezone
import uuid

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import ensure_safe_test_database_url, get_settings
from app.db.session import get_engine
from app.models import Note, User


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Provide an isolated PostgreSQL session that rolls back all changes after each test."""
    settings = get_settings()
    ensure_safe_test_database_url(settings.database_url)
    engine = get_engine()
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


def test_alembic_schema_tables_columns_and_index_exist(db_session: Session) -> None:
    """Live local PostgreSQL schema includes users, notes, index, and alembic_version."""
    inspector = inspect(db_session.bind)
    tables = set(inspector.get_table_names())
    assert {"users", "notes", "alembic_version"}.issubset(tables)

    user_cols = {c["name"] for c in inspector.get_columns("users")}
    assert user_cols == {"id", "email", "password_hash", "created_at"}

    user_checks = {
        c["name"] for c in inspector.get_check_constraints("users")
    }
    assert "ck_users_email_lowercase" in user_checks

    note_cols = {c["name"] for c in inspector.get_columns("notes")}
    assert note_cols == {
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

    note_indexes = {idx["name"]: idx["column_names"] for idx in inspector.get_indexes("notes")}
    assert note_indexes.get("ix_notes_user_id_updated_at") == ["user_id", "updated_at"]


def test_create_user_and_note_persists_uuids_defaults_and_utc_timestamps(
    db_session: Session,
) -> None:
    """Creating User and Note generates UUIDs, defaults, and UTC TIMESTAMPTZ values."""
    user = User(
        email=f"m1-user-{uuid.uuid4()}@example.com",
        password_hash="argon2id-placeholder-hash",
    )
    db_session.add(user)
    db_session.flush()

    assert isinstance(user.id, uuid.UUID)
    assert user.created_at.tzinfo == timezone.utc

    note = Note(
        user_id=user.id,
        title=None,
        content="First M1 test note content.",
    )
    db_session.add(note)
    db_session.flush()

    assert isinstance(note.id, uuid.UUID)
    assert note.title is None
    assert note.summary is None
    assert note.summary_is_stale is False
    assert note.summary_generated_at is None
    assert note.created_at.tzinfo == timezone.utc
    assert note.updated_at.tzinfo == timezone.utc


def test_user_email_must_be_unique(db_session: Session) -> None:
    """Duplicate user emails (including case variants) must violate UNIQUE constraint."""
    suffix = uuid.uuid4()
    db_session.add(User(email=f"Dup-{suffix}@Example.com", password_hash="hash-1"))
    db_session.flush()

    db_session.add(User(email=f"dup-{suffix}@example.com", password_hash="hash-2"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


@pytest.mark.parametrize(
    ("raw_email", "expected_email"),
    [
        ("UPPER.{uid}@EXAMPLE.COM", "upper.{uid}@example.com"),
        ("  Mixed.Case.{uid}@Example.ORG \t", "mixed.case.{uid}@example.org"),
    ],
)
def test_user_email_normalized_to_lowercase_in_postgresql(
    db_session: Session,
    raw_email: str,
    expected_email: str,
) -> None:
    """Uppercase and mixed-case emails are persisted as lowercase in PostgreSQL."""
    uid = uuid.uuid4()
    user = User(
        email=raw_email.format(uid=uid),
        password_hash="argon2id-placeholder-hash",
    )
    db_session.add(user)
    db_session.flush()

    stored_email = db_session.execute(
        text("SELECT email FROM users WHERE id = :uid"),
        {"uid": user.id},
    ).scalar_one()
    assert stored_email == expected_email.format(uid=uid)


def test_database_rejects_uppercase_email_without_orm_normalization(
    db_session: Session,
) -> None:
    """PostgreSQL CHECK constraint rejects uppercase email inserted directly."""
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO users (id, email, password_hash) "
                "VALUES (:id, :email, :password_hash)"
            ),
            {
                "id": uuid.uuid4(),
                "email": f"RAW.UPPER.{uuid.uuid4()}@EXAMPLE.COM",
                "password_hash": "hash",
            },
        )
    db_session.rollback()


def test_note_requires_existing_user_foreign_key(db_session: Session) -> None:
    """Inserting a note for a non-existent user must fail FK validation."""
    orphan_note = Note(
        user_id=uuid.uuid4(),
        content="Orphan note",
    )
    db_session.add(orphan_note)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_deleting_user_cascades_to_notes(db_session: Session) -> None:
    """Deleting a user must cascade and remove their notes via ON DELETE CASCADE."""
    user = User(
        email=f"cascade-{uuid.uuid4()}@example.com",
        password_hash="hash-cascade",
    )
    db_session.add(user)
    db_session.flush()

    note = Note(user_id=user.id, content="Note to be cascaded.")
    db_session.add(note)
    db_session.flush()
    note_id = note.id

    db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user.id})
    db_session.flush()

    remaining = db_session.execute(
        text("SELECT id FROM notes WHERE id = :nid"), {"nid": note_id}
    ).scalar_one_or_none()
    assert remaining is None
