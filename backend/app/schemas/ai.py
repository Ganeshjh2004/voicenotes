"""Pydantic response schemas for transcription and note summarization endpoints."""

from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict


class TranscriptionResponse(BaseModel):
    """Transcript text returned by POST /api/v1/transcriptions (api-spec §5.9)."""

    text: str


class NoteSummaryResponse(BaseModel):
    """Summary payload returned by POST /api/v1/notes/{id}/summary (api-spec §5.10)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    summary: str
    summary_is_stale: bool
    summary_generated_at: datetime
