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
