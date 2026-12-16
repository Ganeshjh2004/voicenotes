"""Unit tests for note schemas, title fallback derivation, and validation."""

import pytest
from pydantic import ValidationError

from app.schemas.notes import (
    CONTENT_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    NoteCreateRequest,
    NoteUpdateRequest,
)
from app.services.note_service import derive_display_title, normalize_title


def test_normalize_title_turns_blank_into_none() -> None:
    """Empty and whitespace-only titles normalize to None while preserving text."""
    assert normalize_title(None) is None
    assert normalize_title("") is None
    assert normalize_title("   \t\n  ") is None
    assert normalize_title("Meeting idea") == "Meeting idea"


def test_derive_display_title_uses_stored_title_or_first_non_empty_line() -> None:
    """Display title uses stored title when present, otherwise first content line."""
    assert derive_display_title("Custom Title", "Body line") == "Custom Title"
    assert derive_display_title(None, "First line\nSecond line") == "First line"
    assert derive_display_title(None, "\n  \n  Actual first line  \nMore") == "Actual first line"

    long_first_line = "A" * 250
    derived = derive_display_title(None, long_first_line)
    assert len(derived) == TITLE_MAX_LENGTH
    assert derived == "A" * TITLE_MAX_LENGTH


def test_note_create_request_validation() -> None:
    """NoteCreateRequest enforces non-blank content and length limits."""
    valid = NoteCreateRequest(title="   ", content="Hello world")
    assert valid.title is None
    assert valid.content == "Hello world"

    max_valid = NoteCreateRequest(
        title="T" * TITLE_MAX_LENGTH,
        content="C" * CONTENT_MAX_LENGTH,
    )
    assert len(max_valid.title or "") == TITLE_MAX_LENGTH
    assert len(max_valid.content) == CONTENT_MAX_LENGTH

    for bad_content in ("", "   \n\t ", "C" * (CONTENT_MAX_LENGTH + 1)):
        with pytest.raises(ValidationError):
            NoteCreateRequest(content=bad_content)

    with pytest.raises(ValidationError):
        NoteCreateRequest(title="T" * (TITLE_MAX_LENGTH + 1), content="Valid")


def test_note_update_request_distinguishes_omitted_vs_null_and_rejects_empty() -> None:
    """NoteUpdateRequest tracks model_fields_set and rejects empty or null content."""
    with pytest.raises(ValidationError):
        NoteUpdateRequest()

    with pytest.raises(ValidationError):
        NoteUpdateRequest(content=None)

    with pytest.raises(ValidationError):
        NoteUpdateRequest(content="   ")

    title_cleared = NoteUpdateRequest(title=None)
    assert "title" in title_cleared.model_fields_set
    assert "content" not in title_cleared.model_fields_set
    assert title_cleared.title is None

    content_only = NoteUpdateRequest(content="Updated")
    assert "title" not in content_only.model_fields_set
    assert "content" in content_only.model_fields_set
    assert content_only.content == "Updated"
