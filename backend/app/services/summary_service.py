"""On-demand note summarization service (decoupled from FastAPI types)."""

from collections.abc import Callable
from datetime import datetime, timezone
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.exceptions import NoteNotFoundError
from app.models.note import Note
from app.services.ai.base import (
    AIProviderEmptyOutputError,
    AIProviderResponseError,
    CHARS_PER_TOKEN_SAFETY_FACTOR,
    SummarizerProvider,
)


def generate_note_summary(
    db: Session,
    *,
    note_id: uuid.UUID,
    user_id: uuid.UUID,
    summarizer_factory: Callable[[], SummarizerProvider],
    max_output_tokens: int,
) -> Note:
    """Generate and persist a summary for an owned note without touching content/title/updated_at."""
    note = db.scalar(
        select(Note).where(Note.id == note_id, Note.user_id == user_id)
    )
    if note is None:
        raise NoteNotFoundError()

    summarizer = summarizer_factory()
    result = summarizer.summarize(note.content)

    raw_summary = getattr(result, "summary", None)
    if not isinstance(raw_summary, str):
        raise AIProviderResponseError(
            "Summarization provider returned a malformed response."
        )

    summary_text = raw_summary.strip()
    if not summary_text:
        raise AIProviderEmptyOutputError(
            "Summarization provider returned an empty summary."
        )

    max_chars = max_output_tokens * CHARS_PER_TOKEN_SAFETY_FACTOR
    if len(summary_text) > max_chars:
        raise AIProviderResponseError(
            "Summarization provider output exceeded safety limit."
        )

    generated_at = datetime.now(timezone.utc)
    updated_note = db.scalar(
        update(Note)
        .where(Note.id == note_id, Note.user_id == user_id)
        .values(
            summary=summary_text,
            summary_is_stale=False,
            summary_generated_at=generated_at,
            # Preserve updated_at explicitly so SQLAlchemy onupdate does not bump it.
            updated_at=Note.updated_at,
        )
        .returning(Note)
    )
    if updated_note is None:
        db.rollback()
        raise NoteNotFoundError()

    db.commit()
    db.refresh(updated_note)
    return updated_note
