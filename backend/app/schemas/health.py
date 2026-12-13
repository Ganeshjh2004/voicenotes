"""Schemas for health and standard error responses."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response payload for a healthy application and database check."""

    status: Literal["healthy"]
    database: Literal["connected"]


class ErrorDetail(BaseModel):
    """Error payload details matching the standard API error envelope."""

    code: str
    message: str


class ErrorResponse(BaseModel):
    """Standard API error envelope (D-025)."""

    error: ErrorDetail
