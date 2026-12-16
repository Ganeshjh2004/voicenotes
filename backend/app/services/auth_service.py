"""Authentication business logic (decoupled from HTTP/FastAPI types)."""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import DuplicateEmailError, InvalidCredentialsError
from app.core.security import (
    create_access_token,
    hash_password,
    verify_dummy_password,
    verify_password,
)
from app.models.user import User


def normalize_email(email: str) -> str:
    """Strip surrounding whitespace and convert email to lowercase."""
    return email.strip().lower()


def get_user_by_email(db: Session, email: str) -> User | None:
    """Look up a user by normalized email address."""
    normalized_email = normalize_email(email)
    return db.scalar(select(User).where(User.email == normalized_email))


def get_user_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    """Look up a user by UUID primary key."""
    return db.scalar(select(User).where(User.id == user_id))


def register_user(db: Session, *, email: str, password: str) -> User:
    """Register a new user with normalized email and Argon2id password hash."""
    normalized_email = normalize_email(email)
    if get_user_by_email(db, normalized_email) is not None:
        raise DuplicateEmailError()

    password_hash = hash_password(password)
    user = User(email=normalized_email, password_hash=password_hash)
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateEmailError() from exc

    db.refresh(user)
    return user


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    settings: Settings,
) -> tuple[str, int]:
    """Verify credentials and return a signed JWT access token and lifetime."""
    user = get_user_by_email(db, email)
    if user is None:
        verify_dummy_password(password)
        raise InvalidCredentialsError()

    if not verify_password(password, user.password_hash):
        raise InvalidCredentialsError()

    return create_access_token(user_id=user.id, settings=settings)
