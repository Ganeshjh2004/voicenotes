"""Application domain exceptions decoupled from HTTP framework types."""


class AppError(Exception):
    """Base application error translated to the standard API error envelope."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


class ConfigurationError(AppError):
    """Raised when required runtime configuration or secrets are missing."""

    def __init__(
        self,
        message: str = "Application authentication configuration is incomplete.",
    ) -> None:
        super().__init__(
            status_code=500,
            code="CONFIGURATION_ERROR",
            message=message,
        )


class DuplicateEmailError(AppError):
    """Raised when attempting to register an email that already exists."""

    def __init__(
        self,
        message: str = "An account with this email already exists.",
    ) -> None:
        super().__init__(
            status_code=409,
            code="DUPLICATE_EMAIL",
            message=message,
        )


class InvalidCredentialsError(AppError):
    """Raised for invalid login email or password without revealing which failed."""

    def __init__(
        self,
        message: str = "Invalid email or password.",
    ) -> None:
        super().__init__(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message=message,
            headers={"WWW-Authenticate": "Bearer"},
        )


class AuthenticationError(AppError):
    """Raised when bearer authentication is missing, invalid, or expired."""

    def __init__(
        self,
        message: str = "Authentication required.",
    ) -> None:
        super().__init__(
            status_code=401,
            code="UNAUTHENTICATED",
            message=message,
            headers={"WWW-Authenticate": "Bearer"},
        )


class NoteNotFoundError(AppError):
    """Raised when a note does not exist or belongs to another user."""

    def __init__(
        self,
        message: str = "Note not found.",
    ) -> None:
        super().__init__(
            status_code=404,
            code="NOTE_NOT_FOUND",
            message=message,
        )


class AudioTooLargeError(AppError):
    """Raised when an uploaded audio payload exceeds the configured byte limit."""

    def __init__(self, max_bytes: int) -> None:
        super().__init__(
            status_code=413,
            code="AUDIO_TOO_LARGE",
            message=f"Audio file exceeds the maximum allowed size of {max_bytes} bytes.",
        )


class UnsupportedAudioFormatError(AppError):
    """Raised when an uploaded audio content type is not supported."""

    def __init__(
        self,
        message: str = "Unsupported audio format.",
    ) -> None:
        super().__init__(
            status_code=415,
            code="UNSUPPORTED_AUDIO_FORMAT",
            message=message,
        )


class InvalidAudioError(AppError):
    """Raised when uploaded audio is empty, corrupt, or duration cannot be verified."""

    def __init__(
        self,
        message: str = "Invalid or unreadable audio file.",
    ) -> None:
        super().__init__(
            status_code=422,
            code="INVALID_AUDIO",
            message=message,
        )


class AudioTooLongError(AppError):
    """Raised when audio duration exceeds the configured maximum seconds."""

    def __init__(self, max_seconds: int) -> None:
        super().__init__(
            status_code=422,
            code="AUDIO_TOO_LONG",
            message=f"Audio duration exceeds the maximum allowed length of {max_seconds} seconds.",
        )


class EmptyTranscriptError(AppError):
    """Raised when speech-to-text returns an empty or whitespace-only transcript."""

    def __init__(
        self,
        message: str = "No speech was detected in the audio.",
    ) -> None:
        super().__init__(
            status_code=422,
            code="EMPTY_TRANSCRIPT",
            message=message,
        )


class AIServiceError(AppError):
    """Raised when an external AI provider call fails after error mapping."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            status_code=status_code,
            code=code,
            message=message,
            headers=headers,
        )
