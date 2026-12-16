"""User profile HTTP routes (/api/v1/users/*)."""

from fastapi import APIRouter, Depends, status

from app.deps import get_current_user
from app.models.user import User
from app.schemas.auth import UserResponse
from app.schemas.health import ErrorResponse

router = APIRouter(prefix="/users", tags=["users"])


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "Missing or invalid authentication.",
        }
    },
)
def read_current_user(
    current_user: User = Depends(get_current_user),
) -> UserResponse:
    """Return the authenticated user's safe public profile."""
    return UserResponse.model_validate(current_user)
