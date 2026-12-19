"""FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.db.session import get_engine
from app.routers.auth import router as auth_router
from app.routers.health import router as health_router
from app.routers.notes import router as notes_router
from app.routers.transcriptions import router as transcriptions_router
from app.routers.users import router as users_router
from app.schemas.health import ErrorDetail, ErrorResponse


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Validate configuration on startup and dispose database pool on shutdown."""
    get_settings()
    yield
    if get_engine.cache_info().currsize > 0:
        get_engine().dispose()


def _error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a JSONResponse adhering to the standard D-025 error envelope."""
    payload = ErrorResponse(error=ErrorDetail(code=code, message=message))
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(),
        headers=headers,
    )


def _register_exception_handlers(application: FastAPI) -> None:
    """Register consistent D-025 error handlers across all endpoints."""

    @application.exception_handler(AppError)
    def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    def handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        first_error = exc.errors()[0] if exc.errors() else None
        if first_error:
            loc_parts = [
                str(part)
                for part in first_error.get("loc", ())
                if part != "body"
            ]
            msg = str(first_error.get("msg", "Invalid request input."))
            message = f"{'.'.join(loc_parts)}: {msg}" if loc_parts else msg
        else:
            message = "Invalid request input."
        return _error_response(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="VALIDATION_ERROR",
            message=message,
        )

    @application.exception_handler(StarletteHTTPException)
    def handle_http_exception(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == status.HTTP_404_NOT_FOUND else "HTTP_ERROR"
        message = str(exc.detail) if exc.detail else "Request failed."
        return _error_response(
            status_code=exc.status_code,
            code=code,
            message=message,
            headers=getattr(exc, "headers", None),
        )

    @application.exception_handler(Exception)
    def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        return _error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_ERROR",
            message="An unexpected error occurred.",
        )


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    application = FastAPI(
        title="VoiceNotes API",
        version="0.1.0",
        lifespan=lifespan,
    )
    _register_exception_handlers(application)

    application.include_router(health_router)

    api_v1_router = APIRouter(prefix="/api/v1")
    api_v1_router.include_router(auth_router)
    api_v1_router.include_router(notes_router)
    api_v1_router.include_router(transcriptions_router)
    api_v1_router.include_router(users_router)
    application.include_router(api_v1_router)

    return application


app = create_app()
