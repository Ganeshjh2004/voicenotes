"""Stateless audio transcription HTTP route (/api/v1/transcriptions)."""

from collections.abc import Callable

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.core.config import Settings, get_settings
from app.core.exceptions import AudioTooLargeError
from app.deps import get_current_user, get_stt_provider_factory
from app.models.user import User
from app.routers._ai_errors import map_ai_provider_error
from app.routers._multipart import InMemoryMultipartRoute
from app.schemas.ai import TranscriptionResponse
from app.schemas.health import ErrorResponse
from app.services.ai.base import AIProviderError, SpeechToTextProvider
from app.services.transcription_service import transcribe_audio

router = APIRouter(
    prefix="/transcriptions",
    tags=["transcriptions"],
    route_class=InMemoryMultipartRoute,
)


@router.post(
    "",
    response_model=TranscriptionResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_413_CONTENT_TOO_LARGE: {"model": ErrorResponse},
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
        status.HTTP_504_GATEWAY_TIMEOUT: {"model": ErrorResponse},
    },
)
def create_transcription(
    file: UploadFile = File(...),
    _current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    stt_provider_factory: Callable[[], SpeechToTextProvider] = Depends(
        get_stt_provider_factory
    ),
) -> TranscriptionResponse:
    """Transcribe an uploaded audio file in memory without saving audio or creating a note.

    Note: Per-user rate limiting (D-024) will be attached here via FastAPI Depends
    once thresholds are finalized; the request/response contract will remain unchanged.
    """
    try:
        # Read at most max_audio_bytes + 1 so oversized uploads are bounded in memory.
        audio_bytes = file.file.read(settings.max_audio_bytes + 1)
    finally:
        file.file.close()

    if len(audio_bytes) > settings.max_audio_bytes:
        raise AudioTooLargeError(settings.max_audio_bytes)

    try:
        text = transcribe_audio(
            audio_bytes=audio_bytes,
            content_type=file.content_type,
            stt_provider_factory=stt_provider_factory,
            max_audio_bytes=settings.max_audio_bytes,
            max_audio_seconds=settings.max_audio_seconds,
        )
    except AIProviderError as exc:
        raise map_ai_provider_error(exc, operation="transcription") from exc

    return TranscriptionResponse(text=text)
