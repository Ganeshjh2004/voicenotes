"""Pydantic request and response schemas for notes CRUD endpoints."""

from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TITLE_MAX_LENGTH = 200
CONTENT_MAX_LENGTH = 10_000


def _validate_non_blank_content(value: str) -> str:
    """Reject empty or whitespace-only note content."""
    if not value.strip():
        raise ValueError("Content must not be empty or whitespace-only.")
    return value


def _normalize_optional_title(value: str | None) -> str | None:
    """Normalize empty or whitespace-only titles to None (stored as NULL)."""
    if value is None:
        return None
    if not value.strip():
        return None
    return value


class NoteCreateRequest(BaseModel):
    """Request payload for creating a new note."""

    title: str | None = Field(default=None, max_length=TITLE_MAX_LENGTH)
    content: str = Field(..., min_length=1, max_length=CONTENT_MAX_LENGTH)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        """Convert empty or whitespace-only title strings to None."""
        return _normalize_optional_title(value)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        """Ensure note content is not blank."""
        return _validate_non_blank_content(value)


class NoteUpdateRequest(BaseModel):
    """Request payload for partial updates on an existing note."""

    title: str | None = Field(default=None, max_length=TITLE_MAX_LENGTH)
    content: str | None = Field(default=None, max_length=CONTENT_MAX_LENGTH)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        """Convert empty or whitespace-only title strings to None."""
        return _normalize_optional_title(value)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str | None) -> str | None:
        """Validate non-blank content when provided."""
        if value is None:
            return None
        return _validate_non_blank_content(value)

    @model_validator(mode="after")
    def validate_non_empty_patch(self) -> "NoteUpdateRequest":
        """Reject empty PATCH bodies and explicit null content values."""
        has_title = "title" in self.model_fields_set
        has_content = "content" in self.model_fields_set
        if not has_title and not has_content:
            raise ValueError("At least one of 'title' or 'content' must be provided.")
        if has_content and self.content is None:
            raise ValueError("Content must not be null.")
        return self


class NoteResponse(BaseModel):
    """Public note representation returned by CRUD endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    display_title: str
    content: str
    summary: str | None
    summary_is_stale: bool
    summary_generated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class NoteListResponse(BaseModel):
    """Paginated list of notes owned by the authenticated user."""

    items: list[NoteResponse]
    total: int
    limit: int
    offset: int
