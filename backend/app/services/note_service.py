"""Note CRUD business logic with strict single-query user ownership isolation."""

from datetime import datetime, timezone
from typing import Final
import uuid

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import NoteNotFoundError
from app.models.note import Note

TITLE_MAX_LENGTH: Final[int] = 200
CONTENT_MAX_LENGTH: Final[int] = 10_000
DEFAULT_LIST_LIMIT: Final[int] = 20
MAX_LIST_LIMIT: Final[int] = 100

# Sentinel distinguishing omitted fields from explicit None in partial updates.
UNSET: Final[object] = object()


def normalize_title(title: str | None) -> str | None:
    """Store empty or whitespace-only titles as None (SQL NULL)."""
    if title is None or not title.strip():
        return None
    return title


def derive_display_title(title: str | None, content: str) -> str:
    """Derive presentation title from stored title or first non-empty line of content."""
    if title is not None and title.strip():
        return title

    for line in content.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped[:TITLE_MAX_LENGTH]

    return content.strip()[:TITLE_MAX_LENGTH]


def _validate_title_length(title: str | None) -> None:
    """Enforce maximum title length."""
    if title is not None and len(title) > TITLE_MAX_LENGTH:
        raise ValueError(f"Title must not exceed {TITLE_MAX_LENGTH} characters.")


def _validate_content(content: str) -> None:
    """Enforce non-blank content within maximum length."""
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Content must not be empty or whitespace-only.")
    if len(content) > CONTENT_MAX_LENGTH:
        raise ValueError(f"Content must not exceed {CONTENT_MAX_LENGTH} characters.")


def create_note(
    db: Session,
    *,
    user_id: uuid.UUID,
    title: str | None,
    content: str,
) -> Note:
    """Create a new note owned by the authenticated user."""
    _validate_title_length(title)
    _validate_content(content)

    note = Note(
        user_id=user_id,
        title=normalize_title(title),
        content=content,
        summary=None,
        summary_is_stale=False,
        summary_generated_at=None,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def list_notes(
    db: Session,
    *,
    user_id: uuid.UUID,
    q: str | None = None,
    limit: int = DEFAULT_LIST_LIMIT,
    offset: int = 0,
) -> tuple[list[Note], int]:
    """List, search, and paginate notes scoped strictly to the authenticated user."""
    filters = [Note.user_id == user_id]

    if q is not None and q.strip():
        search_term = q.strip()
        escaped = (
            search_term.replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        pattern = f"%{escaped}%"
        filters.append(
            or_(
                Note.title.ilike(pattern, escape="\\"),
                Note.content.ilike(pattern, escape="\\"),
            )
        )

    total = db.scalar(select(func.count()).select_from(Note).where(*filters)) or 0
    stmt = (
        select(Note)
        .where(*filters)
        .order_by(Note.updated_at.desc(), Note.id.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list(db.scalars(stmt))
    return items, total


def get_note(
    db: Session,
    *,
    note_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Note:
    """Fetch a single note filtered by both id and user_id in one query."""
    note = db.scalar(
        select(Note).where(Note.id == note_id, Note.user_id == user_id)
    )
    if note is None:
        raise NoteNotFoundError()
    return note


def update_note(
    db: Session,
    *,
    note_id: uuid.UUID,
    user_id: uuid.UUID,
    title: str | None | object = UNSET,
    content: str | object = UNSET,
) -> Note:
    """Partially update an owned note and track summary staleness when content changes."""
    note = db.scalar(
        select(Note).where(Note.id == note_id, Note.user_id == user_id)
    )
    if note is None:
        raise NoteNotFoundError()

    title_changed = False
    new_title: str | None = note.title
    if title is not UNSET:
        if title is not None and not isinstance(title, str):
            raise ValueError("Title must be a string or null.")
        _validate_title_length(title)
        new_title = normalize_title(title)
        title_changed = new_title != note.title

    content_changed = False
    new_content: str = note.content
    if content is not UNSET:
        if not isinstance(content, str):
            raise ValueError("Content must be a string.")
        _validate_content(content)
        new_content = content
        content_changed = new_content != note.content

    if not title_changed and not content_changed:
        return note

    if title_changed:
        note.title = new_title

    if content_changed:
        note.content = new_content
        if note.summary is not None:
            note.summary_is_stale = True

    note.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(note)
    return note


def delete_note(
    db: Session,
    *,
    note_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    """Hard-delete a note filtered by both id and user_id in a single query."""
    result = db.execute(
        delete(Note).where(Note.id == note_id, Note.user_id == user_id)
    )
    if result.rowcount == 0:
        db.rollback()
        raise NoteNotFoundError()
    db.commit()
