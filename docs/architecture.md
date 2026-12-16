# VoiceNotes — Architecture

**Purpose:** Define the VoiceNotes V1 system structure, component responsibilities, data flow, and architectural boundaries.

**Status:** Draft — design baseline  
**Last updated:** December 10, 2026  
**Related decisions:** D-001, D-005, D-006, D-009, D-012, D-013, D-019, D-020, D-023, D-026, D-027

## 1. System overview

VoiceNotes V1 is a web application backed by a shared, client-agnostic REST API.

The web client communicates with a FastAPI backend. The backend handles authentication, note operations, transcription requests, and summary generation. PostgreSQL stores users and notes.

Speech-to-text and LLM providers are external services accessed through replaceable interfaces.

Original audio is processed transiently and is not stored.

### Component diagram

```mermaid
flowchart TB
    U[User]
    W[Web Client]
    API[FastAPI Backend]
    R[Routers]
    S[Services]
    M[SQLAlchemy Models]
    DB[(PostgreSQL)]
    STT[Speech-to-Text Provider]
    LLM[LLM Provider]

    U --> W
    W -->|HTTPS REST API| API
    API --> R
    R --> S
    S --> M
    M --> DB
    S -->|Transient audio request| STT
    S -->|Summary request| LLM
    STT -->|Transcript text| S
    LLM -->|Summary text| S
```

The transcription and LLM providers are not selected yet.

## 2. Architectural principles

1. One shared backend and database.
2. Versioned, client-agnostic REST API.
3. Three application layers: routers, services, models.
4. Synchronous SQLAlchemy 2.0.
5. Plain `def` FastAPI endpoints.
6. Strict user-level data isolation.
7. External AI providers accessed through replaceable interfaces.
8. No original audio persistence.
9. No repository layer in V1.

These follow the approved decisions in the decision log.

## 3. Layer responsibilities

### 3.1 Routers

Location: `backend/app/routers/`

Responsibilities:
- Define HTTP endpoints.
- Parse path, query, and request-body parameters.
- Apply authentication dependencies.
- Call the appropriate service.
- Return response schemas and HTTP status codes.
- Translate known application errors into the agreed API error format.

Restrictions:
- Must not contain SQLAlchemy queries.
- Must not access the database directly.
- Must not contain substantial business logic.

### 3.2 Services

Location: `backend/app/services/`

Responsibilities:
- Implement application business logic.
- Coordinate note operations.
- Enforce ownership through appropriately scoped queries.
- Coordinate transcription and summary generation.
- Apply summary-staleness rules.
- Coordinate external provider interfaces.

Restrictions:
- Must not import FastAPI types.
- Must not depend on HTTP request or response objects.
- Must not expose provider-specific implementation details to routers.

### 3.3 Models and persistence

Location: `backend/app/models/` and `backend/app/db/`

Responsibilities:
- Define SQLAlchemy entities.
- Configure database engine and sessions.
- Represent relationships and constraints.
- Persist and retrieve data.

Pydantic schemas are separate from SQLAlchemy models.

### Layer dependency diagram

```mermaid
flowchart TD
    A[Router]
    B[Service]
    C[SQLAlchemy Model]
    D[(PostgreSQL)]

    A --> B
    B --> C
    C --> D
```

## 4. Important request flows

### 4.1 Create a typed note

```mermaid
sequenceDiagram
    participant Client
    participant Router
    participant Service
    participant DB as PostgreSQL

    Client->>Router: POST /api/v1/notes
    Router->>Router: Validate request and authentication
    Router->>Service: Create note for current user
    Service->>DB: Insert note with user_id
    DB-->>Service: Created note
    Service-->>Router: Note result
    Router-->>Client: 201 Created
```

The service associates the note with the authenticated user. The client cannot choose another user's `user_id`.

### 4.2 Delete a note

```mermaid
sequenceDiagram
    participant Client
    participant Router
    participant Service
    participant DB as PostgreSQL

    Client->>Router: DELETE /api/v1/notes/{id}
    Router->>Service: Delete note(id, current_user_id)
    Service->>DB: DELETE filtered by id AND user_id
    DB-->>Service: Deletion result
    Service-->>Router: Success or not found
    Router-->>Client: 204 or 404
```

Every note query must filter by both `id` and `user_id` in one query. Do not fetch by ID and check ownership afterward.

### 4.3 Transcribe and save a voice note

```mermaid
sequenceDiagram
    participant Client
    participant Router
    participant Service
    participant STT as STT Provider

    Client->>Router: POST /api/v1/transcriptions
    Router->>Service: Transcribe uploaded audio
    Service->>Service: Validate audio duration and upload
    Service->>STT: Send audio transiently
    STT-->>Service: Transcript text
    Service-->>Router: Transcript text
    Router-->>Client: 200 OK with transcript
    Note over Client: User reviews and edits transcript
    Client->>Router: POST /api/v1/notes
    Note over Router: Normal note creation flow
```

The transcription endpoint does not create a note. The user reviews the returned transcript and explicitly saves it through the note creation endpoint.

Original audio is not persisted.

### 4.4 Generate a summary

```mermaid
sequenceDiagram
    participant Client
    participant Router
    participant Service
    participant LLM
    participant DB as PostgreSQL

    Client->>Router: POST /api/v1/notes/{id}/summary
    Router->>Service: Generate summary(id, user_id)
    Service->>DB: Fetch note filtered by id AND user_id
    DB-->>Service: Note content
    Service->>LLM: Summarize note content
    LLM-->>Service: Summary text
    Service->>DB: Store summary and clear stale flag
    Service-->>Router: Updated note
    Router-->>Client: Summary response
```

The original note content is never overwritten.

## 5. Client-agnostic API

The backend must not depend on the web frontend's framework or implementation.

The API:
- Uses REST and JSON for normal note operations.
- Uses multipart upload for transcription.
- Uses bearer-token authentication.
- Uses version prefix `/api/v1`.
- Returns stable response and error contracts.
- Enforces authorization on the server.

A future mobile client can consume the same API without changing the backend architecture.

### Client relationship

```mermaid
flowchart TD
    WEB[Web Client - V1]
    MOBILE[Mobile Client - Future]
    API[Shared FastAPI REST API]
    DB[(Shared PostgreSQL)]

    WEB --> API
    MOBILE -.-> API
    API --> DB
```

Mobile is not part of V1 implementation.

## 6. Configuration and environment handling

Configuration must be loaded from environment variables.

Secrets must not be committed to source control.

The actual settings and names should be defined in the implementation documentation and `.env.example`.

Known configuration requirements include:
- `APP_ENV` (`development`, `test`, `production`) and `DEBUG`.
- `DATABASE_URL` (PostgreSQL URL).
- `JWT_SECRET_KEY` (HMAC signing secret; required and >= 32 characters in `production`).
- `JWT_ALGORITHM` (`HS256` default) and `ACCESS_TOKEN_EXPIRE_MINUTES` (`1440` default = 24 hours).
- External AI credentials when providers are selected.
- Rate-limit configuration (thresholds TBD).

Specific environment-variable names and logging implementation are TBD.

## 7. Deployment overview

The application must be deployed over HTTPS early enough to test browser microphone access.

Deployment provider: **Render** (D-036) with **Neon PostgreSQL** (D-034), native Python build (D-037).

The deployment process must eventually cover:
- FastAPI backend.
- PostgreSQL database.
- Environment-based secrets.
- Database migrations.
- HTTPS.
- Health monitoring.

M0 includes an early health endpoint deployment. Exact hosting and CI choices are not yet approved.

## 8. Backend folder structure

Follow D-027.

```text
voicenotes/
├── AGENTS.md
├── README.md
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── deps.py
│   │   ├── core/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   │   └── ai/
│   │   └── routers/
│   ├── migrations/
│   ├── tests/
│   │   ├── unit/
│   │   └── integration/
│   └── .env.example
└── docs/
    ├── project-handoff.md
    ├── decision-log.md
    ├── architecture.md
    ├── design.md
    ├── database.md
    ├── api-spec.md
    ├── testing-strategy.md
    ├── security.md
    ├── development-workflow.md
    └── debugging-journal.md
```

### Folder responsibilities

| Folder/file | Responsibility |
|---|---|
| `app/main.py` | Create FastAPI application and register routers. |
| `app/deps.py` | Shared FastAPI dependencies, including authenticated-user dependencies. |
| `app/core/` | Application configuration, domain exceptions (`exceptions.py`), and Argon2id/JWT security utilities (`security.py`). |
| `app/db/` | SQLAlchemy engine, session factory, and database configuration. |
| `app/models/` | SQLAlchemy database entities (`User`, `Note`). |
| `app/schemas/` | Pydantic request and response schemas (`auth.py`, `health.py`, `notes.py`). |
| `app/services/` | Business logic and service coordination (`auth_service.py`, `health_service.py`, `note_service.py`). |
| `app/services/ai/` | STT and summarizer interfaces and implementations. |
| `app/routers/` | HTTP route definitions (`auth.py`, `health.py`, `notes.py`, `users.py`). |
| `migrations/` | Alembic migrations. |
| `scripts/check_db.py` | Standalone PostgreSQL connectivity check (`SELECT 1`). |
| `tests/conftest.py` | Session-wide localhost-only test database safety guard. |
| `tests/unit/` | Isolated unit tests. |
| `tests/integration/` | Tests involving application and database integration. |
| `docs/` | Project decisions, contracts, architecture, testing, and engineering records. |
| `AGENTS.md` | Persistent coding-agent instructions. |
| `README.md` | Project introduction and setup guidance. |

## 9. Proposed (not yet decided)

These are recommendations, not approved decisions:

- Keep provider-specific STT and LLM code behind interfaces so providers can be changed without changing note services.
- Keep deployment configuration separate from application business logic.
- Use database migrations for every production schema change.
- Avoid adding abstractions until an actual implementation need justifies them.

## 10. Unresolved architecture choices

| Item | Status |
|---|---|
| Frontend framework | TBD |
| TypeScript | TBD |
| Frontend state management | TBD |
| Frontend routing | TBD |
| Browser token storage | TBD |
| Hosting provider | Approved: Render (D-036) + Neon (D-034) |
| STT provider | TBD |
| LLM provider | TBD |
| Python version | Approved: Python 3.13 with `uv` |
| Logging approach | TBD |
| CI setup | TBD |

Do not silently resolve these choices during implementation.
