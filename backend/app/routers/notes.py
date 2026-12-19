"""Notes CRUD HTTP routes (/api/v1/notes/*)."""

from collections.abc import Callable
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.deps import get_current_user, get_db, get_summarizer_provider_factory
from app.models.note import Note
from app.models.user import User
from app.routers._ai_errors import map_ai_provider_error
from app.schemas.ai import NoteSummaryResponse
from app.schemas.health import ErrorResponse
from app.schemas.notes import (
    NoteCreateRequest,
    NoteListResponse,
    NoteResponse,
    NoteUpdateRequest,
)
from app.services.ai.base import AIProviderError, SummarizerProvider
from app.services.note_service import (
    DEFAULT_LIST_LIMIT,
    MAX_LIST_LIMIT,
    UNSET,
    create_note,
    delete_note,
    derive_display_title,
    get_note,
    list_notes,
    update_note,
)
from app.services.summary_service import generate_note_summary

router = APIRouter(prefix="/notes", tags=["notes"])


def _to_note_response(note: Note) -> NoteResponse:
    """Serialize an ORM Note model into the public NoteResponse contract."""
    return NoteResponse(
        id=note.id,
        title=note.title,
        display_title=derive_display_title(note.title, note.content),
        content=note.content,
        summary=note.summary,
        summary_is_stale=note.summary_is_stale,
        summary_generated_at=note.summary_generated_at,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


@router.post(
    "",
    response_model=NoteResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "Missing or invalid authentication.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": ErrorResponse,
            "description": "Invalid note payload.",
        },
    },
)
def create_note_endpoint(
    payload: NoteCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> NoteResponse:
    """Create a new note owned by the authenticated user."""
    note = create_note(
        db,
        user_id=current_user.id,
        title=payload.title,
        content=payload.content,
    )
    return _to_note_response(note)


@router.get(
    "",
    response_model=NoteListResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "Missing or invalid authentication.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": ErrorResponse,
            "description": "Invalid search or pagination parameters.",
        },
    },
)
def list_notes_endpoint(
    q: str | None = Query(default=None, description="Case-insensitive search across title and content."),
    limit: int = Query(default=DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> NoteListResponse:
    """List, search, and paginate notes owned by the authenticated user."""
    notes, total = list_notes(
        db,
        user_id=current_user.id,
        q=q,
        limit=limit,
        offset=offset,
    )
    return NoteListResponse(
        items=[_to_note_response(note) for note in notes],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{note_id}",
    response_model=NoteResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "Missing or invalid authentication.",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Note not found.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": ErrorResponse,
            "description": "Invalid note UUID.",
        },
    },
)
def get_note_endpoint(
    note_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> NoteResponse:
    """Retrieve a single note owned by the authenticated user."""
    note = get_note(db, note_id=note_id, user_id=current_user.id)
    return _to_note_response(note)


@router.patch(
    "/{note_id}",
    response_model=NoteResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "Missing or invalid authentication.",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Note not found.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": ErrorResponse,
            "description": "Invalid or empty update payload.",
        },
    },
)
def update_note_endpoint(
    note_id: uuid.UUID,
    payload: NoteUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> NoteResponse:
    """Partially update title and/or content of an owned note."""
    title_arg = payload.title if "title" in payload.model_fields_set else UNSET
    content_arg = (
        payload.content
        if "content" in payload.model_fields_set and payload.content is not None
        else UNSET
    )
    note = update_note(
        db,
        note_id=note_id,
        user_id=current_user.id,
        title=title_arg,
        content=content_arg,
    )
    return _to_note_response(note)


@router.delete(
    "/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "Missing or invalid authentication.",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Note not found.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": ErrorResponse,
            "description": "Invalid note UUID.",
        },
    },
)
def delete_note_endpoint(
    note_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    """Permanently delete a note owned by the authenticated user."""
    delete_note(db, note_id=note_id, user_id=current_user.id)


@router.post(
    "/{note_id}/summary",
    response_model=NoteSummaryResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
        status.HTTP_504_GATEWAY_TIMEOUT: {"model": ErrorResponse},
    },
)
def summarize_note_endpoint(
    note_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    summarizer_factory: Callable[[], SummarizerProvider] = Depends(
        get_summarizer_provider_factory
    ),
) -> NoteSummaryResponse:
    """Generate or regenerate an AI summary for an owned note on explicit request.

    Note: Per-user rate limiting (D-024) will be attached here via FastAPI Depends
    once thresholds are finalized; the request/response contract will remain unchanged.
    """
    try:
        updated_note = generate_note_summary(
            db,
            note_id=note_id,
            user_id=current_user.id,
            summarizer_factory=summarizer_factory,
            max_output_tokens=settings.summary_max_output_tokens,
        )
    except AIProviderError as exc:
        raise map_ai_provider_error(exc, operation="summary") from exc

    return NoteSummaryResponse.model_validate(updated_note)
