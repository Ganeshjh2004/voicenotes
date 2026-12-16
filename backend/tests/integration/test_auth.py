"""Integration tests for M2 authentication endpoints and dependencies."""

from collections.abc import Generator
from datetime import timedelta
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ensure_safe_test_database_url, get_settings
from app.core.security import create_access_token
from app.db.session import get_db, get_engine
from app.main import create_app
from app.models.user import User

TEST_JWT_SECRET = "integration-test-jwt-secret-key-at-least-32-chars"


@pytest.fixture
def auth_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, Session], None, None]:
    """Provide a FastAPI TestClient backed by an isolated local PostgreSQL transaction."""
    base_settings = get_settings()
    ensure_safe_test_database_url(base_settings.database_url)

    monkeypatch.setenv("DATABASE_URL", base_settings.database_url)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440")
    get_settings.cache_clear()

    engine = get_engine()
    connection = engine.connect()
    transaction = connection.begin()
    db_session = Session(bind=connection, join_transaction_mode="create_savepoint")

    application = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    application.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(application) as client:
            yield client, db_session
    finally:
        application.dependency_overrides.clear()
        db_session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()
        get_settings.cache_clear()


def test_register_user_success_stores_lowercase_email_and_argon2id_hash(
    auth_client: tuple[TestClient, Session],
) -> None:
    """Registration normalizes email, hashes password with Argon2id, and returns 201."""
    client, db_session = auth_client
    unique_email = f"  Alice.Smith.{uuid.uuid4()}@Example.COM  "
    raw_password = "correct-password-123"

    response = client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": raw_password},
    )

    assert response.status_code == 201
    data = response.json()
    expected_email = unique_email.strip().lower()
    assert data["email"] == expected_email
    assert "id" in data
    assert "created_at" in data
    assert "password" not in data
    assert "password_hash" not in data

    stored_user = db_session.scalar(select(User).where(User.email == expected_email))
    assert stored_user is not None
    assert stored_user.email == expected_email
    assert stored_user.password_hash != raw_password
    assert stored_user.password_hash.startswith("$argon2id$")


def test_register_duplicate_email_returns_409_error_envelope(
    auth_client: tuple[TestClient, Session],
) -> None:
    """Registering a duplicate email (even with different case) returns 409."""
    client, _ = auth_client
    suffix = uuid.uuid4()
    first = client.post(
        "/api/v1/auth/register",
        json={"email": f"dup.{suffix}@example.com", "password": "password123"},
    )
    assert first.status_code == 201

    second = client.post(
        "/api/v1/auth/register",
        json={"email": f"  DUP.{suffix}@EXAMPLE.COM ", "password": "otherpassword"},
    )
    assert second.status_code == 409
    assert second.json() == {
        "error": {
            "code": "DUPLICATE_EMAIL",
            "message": "An account with this email already exists.",
        }
    }


def test_register_handles_database_uniqueness_race_safely(
    auth_client: tuple[TestClient, Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent registration race hitting DB UNIQUE constraint returns 409 cleanly."""
    client, _ = auth_client
    email = f"race.{uuid.uuid4()}@example.com"

    first = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    assert first.status_code == 201

    # Simulate a concurrent request slipping past the SELECT pre-check
    monkeypatch.setattr("app.services.auth_service.get_user_by_email", lambda _db, _e: None)

    raced = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password456"},
    )
    assert raced.status_code == 409
    assert raced.json()["error"]["code"] == "DUPLICATE_EMAIL"
    assert "IntegrityError" not in raced.text
    assert "users_email_key" not in raced.text


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("not-an-email", "password123"),
        ("   ", "password123"),
        ("valid@example.com", "short7!"),
        ("valid@example.com", "x" * 129),
    ],
)
def test_register_rejects_invalid_email_and_password_lengths(
    auth_client: tuple[TestClient, Session],
    email: str,
    password: str,
) -> None:
    """Invalid email or password outside 8-128 chars returns 422 error envelope."""
    client, _ = auth_client
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert password not in response.text


def test_login_success_and_generic_error_for_wrong_credentials(
    auth_client: tuple[TestClient, Session],
) -> None:
    """Login succeeds with normalized email and returns identical 401 for wrong creds."""
    client, _ = auth_client
    email = f"login.{uuid.uuid4()}@example.com"
    password = "my-secure-password"

    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert reg.status_code == 201

    ok = client.post(
        "/api/v1/auth/login",
        json={"email": f"  {email.upper()} ", "password": password},
    )
    assert ok.status_code == 200
    token_data = ok.json()
    assert token_data["token_type"] == "bearer"
    assert token_data["expires_in"] == 86400
    assert isinstance(token_data["access_token"], str) and token_data["access_token"]
    assert "password" not in token_data

    wrong_pw = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "wrong-password"},
    )
    unknown_email = client.post(
        "/api/v1/auth/login",
        json={"email": f"missing.{uuid.uuid4()}@example.com", "password": "wrong-password"},
    )

    assert wrong_pw.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_pw.json() == unknown_email.json() == {
        "error": {
            "code": "INVALID_CREDENTIALS",
            "message": "Invalid email or password.",
        }
    }
    assert wrong_pw.headers.get("www-authenticate") == "Bearer"


def test_users_me_with_valid_token_and_auth_failures(
    auth_client: tuple[TestClient, Session],
) -> None:
    """GET /api/v1/users/me works with valid token and rejects missing/invalid/expired/deleted."""
    client, db_session = auth_client
    email = f"me.{uuid.uuid4()}@example.com"
    password = "user-me-password"

    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert reg.status_code == 201
    user_id = reg.json()["id"]

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    token = login_res.json()["access_token"]

    # Valid token (also ignores untrusted query param user_id)
    me = client.get(
        f"/api/v1/users/me?user_id={uuid.uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me.status_code == 200
    assert me.json()["id"] == user_id
    assert me.json()["email"] == email
    assert "password_hash" not in me.json()

    # Missing token
    missing = client.get("/api/v1/users/me")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "UNAUTHENTICATED"

    # Non-bearer scheme
    basic = client.get(
        "/api/v1/users/me",
        headers={"Authorization": "Basic dXNlcjpwYXNz"},
    )
    assert basic.status_code == 401
    assert basic.json()["error"]["code"] == "UNAUTHENTICATED"

    # Invalid / malformed token
    malformed = client.get(
        "/api/v1/users/me",
        headers={"Authorization": "Bearer not.a.valid.jwt"},
    )
    assert malformed.status_code == 401
    assert malformed.json()["error"]["code"] == "UNAUTHENTICATED"

    # Expired token
    expired_token, _ = create_access_token(
        user_id=uuid.UUID(user_id),
        settings=get_settings(),
        expires_delta=timedelta(seconds=-10),
    )
    expired = client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "UNAUTHENTICATED"

    # Deleted user token
    user_row = db_session.get(User, uuid.UUID(user_id))
    assert user_row is not None
    db_session.delete(user_row)
    db_session.commit()

    deleted = client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert deleted.status_code == 401
    assert deleted.json()["error"]["code"] == "UNAUTHENTICATED"


def test_openapi_schema_exposes_m2_auth_endpoints(
    auth_client: tuple[TestClient, Session],
) -> None:
    """OpenAPI schema includes M2 registration, login, current user, and health endpoints."""
    client, _ = auth_client
    response = client.get("/openapi.json")
    assert response.status_code == 200

    paths = response.json()["paths"]
    assert "/health" in paths
    assert "/api/v1/auth/register" in paths
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/users/me" in paths
