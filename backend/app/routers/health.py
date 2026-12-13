"""Health check HTTP routes."""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.deps import get_db
from app.schemas.health import ErrorDetail, ErrorResponse, HealthResponse
from app.services.health_service import check_database_health

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "Database is unavailable.",
        }
    },
)
def health_check(db: Session = Depends(get_db)) -> HealthResponse | JSONResponse:
    """Verify application and database availability without exposing internals."""
    if check_database_health(db):
        return HealthResponse(status="healthy", database="connected")

    error_payload = ErrorResponse(
        error=ErrorDetail(
            code="DATABASE_UNAVAILABLE",
            message="Database is unavailable.",
        )
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content=error_payload.model_dump(),
    )
