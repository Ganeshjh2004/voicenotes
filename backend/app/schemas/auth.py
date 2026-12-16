"""Pydantic request and response schemas for authentication and user endpoints."""

from datetime import datetime
from typing import Annotated, Literal
import uuid

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field

from app.core.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH


def _strip_and_lower_email(value: object) -> object:
    """Normalize email whitespace and case before format validation."""
    if isinstance(value, str):
        return value.strip().lower()
    return value


NormalizedEmail = Annotated[EmailStr, BeforeValidator(_strip_and_lower_email)]


class RegisterRequest(BaseModel):
    """Request payload for registering a new user account."""

    email: NormalizedEmail
    password: str = Field(
        ...,
        min_length=MIN_PASSWORD_LENGTH,
        max_length=MAX_PASSWORD_LENGTH,
    )


class LoginRequest(BaseModel):
    """Request payload for user login."""

    email: NormalizedEmail
    password: str = Field(
        ...,
        min_length=1,
        max_length=MAX_PASSWORD_LENGTH,
    )


class UserResponse(BaseModel):
    """Safe public user representation omitting password hashes."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    created_at: datetime


class TokenResponse(BaseModel):
    """Bearer access token payload returned on login."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
