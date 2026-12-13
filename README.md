# README.md

**Purpose:** Introduce VoiceNotes, explain the V1 scope, and provide the starting point for developers working in the repository.  
**Status:** Draft  
**Last updated:** 2026-12-11  
**Related decisions:** D-001, D-002, D-004, D-005, D-006, D-008, D-009, D-012, D-013, D-019, D-023, D-026, D-027

---

# VoiceNotes

VoiceNotes is a voice-first note-taking application. Users can type thoughts or record short audio, review and edit the resulting transcript, save notes, and optionally generate AI summaries.

**V1 target:** Web MVP by January 15, 2027.

## 1. V1 features

- Email/password registration and login.
- Multi-user accounts with strict note ownership.
- Create, view, edit, search, and delete notes.
- Type notes or record audio.
- Transcribe recordings and review/edit the transcript before saving.
- Generate summaries only when requested.
- Search note titles and content.
- Paginated note listing.

## 2. Product constraints

- Web first; mobile is a future client of the shared backend.
- Audio is not stored.
- Recording duration is capped at two minutes.
- English is the initial language; Kannada and Hindi are best-effort.
- Custom note titles are optional; otherwise, the first line is used as a display fallback.
- Automatic cleanup and automatic AI titles are excluded from V1.

See `docs/decision-log.md` for the approved rationale and complete decision history.

## 3. Architecture overview

The backend uses three layers:

1. **Routers:** HTTP request and response handling.
2. **Services:** Business logic and AI provider interfaces.
3. **Models/SQLAlchemy:** Database persistence.

The backend is client-agnostic and exposes a versioned API. PostgreSQL is the database, SQLAlchemy 2.0 uses synchronous operations, and Alembic manages migrations.

```mermaid
flowchart TD
    W[Web client] --> API[Versioned FastAPI backend]
    API --> R[Routers]
    R --> S[Services]
    S --> DB[(PostgreSQL)]
    S --> AI[STT and summarization interfaces]
    AI --> P[External AI providers]
```

See `docs/architecture.md` for details.

## 4. Repository structure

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
│   ├── .env.example
│   ├── .python-version
│   ├── alembic.ini
│   ├── pyproject.toml
│   └── uv.lock
└── docs/
    ├── decision-log.md
    ├── architecture.md
    ├── database.md
    ├── api-spec.md
    ├── security.md
    ├── testing-strategy.md
    ├── development-workflow.md
    ├── design.md
    └── debugging-journal.md
```

This is the approved starting structure (D-027). Add files within the appropriate layer rather than introducing a different architecture without approval.

## 5. API overview

Base path: `/api/v1`

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/auth/register` | Register |
| POST | `/auth/login` | Log in |
| GET | `/users/me` | Current user |
| POST | `/notes` | Create note |
| GET | `/notes` | List, search, paginate |
| GET | `/notes/{id}` | Read note |
| PATCH | `/notes/{id}` | Update note |
| DELETE | `/notes/{id}` | Delete note |
| POST | `/transcriptions` | Transcribe audio |
| POST | `/notes/{id}/summary` | Generate summary |

Health endpoint: `GET /health`

See `docs/api-spec.md` for request and response contracts.

## 6. Local setup

### Prerequisites

- Python 3.13
- [`uv`](https://docs.astral.sh/uv/) package and environment manager
- PostgreSQL running locally (for example, PostgreSQL 18 on `localhost:5432`)

### 1. Install backend dependencies

From the repository root:

```powershell
cd backend
uv sync --python 3.13
```

### 2. Create the local PostgreSQL database

Ensure your local PostgreSQL service is running and create a database (for example, `voicenotes`):

```sql
CREATE DATABASE voicenotes;
```

### 3. Configure environment variables

Copy `backend/.env.example` to `backend/.env` and replace the placeholder credentials in `DATABASE_URL` with your local PostgreSQL username, password, host, port, and database name:

```env
APP_NAME=VoiceNotes API
APP_ENV=development
DEBUG=true
DATABASE_URL=postgresql+psycopg://<username>:<password>@localhost:5432/voicenotes
```

Do not commit `backend/.env`.

### 4. Start the FastAPI application

From `backend/`:

```powershell
uv run uvicorn app.main:app --reload
```

### 5. Check the health endpoint

Open or request `GET http://127.0.0.1:8000/health`:

- When PostgreSQL is reachable (`200 OK`):

```json
{
  "status": "healthy",
  "database": "connected"
}
```

- When PostgreSQL is unreachable (`503 Service Unavailable`):

```json
{
  "error": {
    "code": "DATABASE_UNAVAILABLE",
    "message": "Database is unavailable."
  }
}
```

### 6. Run automated tests

From `backend/`:

```powershell
uv run pytest -v
```

### 7. Deployment readiness (hosting provider TBD)

The hosting provider is still **TBD**, so no provider-specific configuration is included. Any deployment target must provide:

- Environment variables: `DATABASE_URL` (PostgreSQL URL), `APP_ENV=production`, `DEBUG=false`, `APP_NAME`
- HTTPS termination (required for browser microphone access in later milestones)
- Start command from `backend/`: `uvicorn app.main:app --host 0.0.0.0 --port <PORT>`

Frontend framework, JWT library, Argon2id package, STT/LLM providers, and CI setup remain **TBD**.

## 7. Configuration and secrets

- Read application configuration from environment variables.
- Keep actual secrets out of source control.
- Maintain `.env.example` with placeholder values only.
- Use separate configuration and credentials for development, testing, and production.
- Never commit real database credentials, JWT secrets, or AI provider keys.

See `docs/security.md`.

## 8. Testing

Testing priorities:

1. Note ownership and cross-user isolation.
2. Authentication and password handling.
3. Notes CRUD, validation, search, and pagination.
4. Summary staleness behavior.
5. Mocked transcription and summarization integrations.
6. Critical deployed web workflows.

Use a dedicated PostgreSQL test database. Automated tests must not call paid AI providers.

See `docs/testing-strategy.md`.

## 9. Development workflow

Work one logical task at a time:

1. Review the relevant decisions and documentation.
2. Understand the task before implementation.
3. Give Antigravity a focused prompt with acceptance criteria.
4. Inspect the generated diff.
5. Run tests and review the output.
6. Explain the implementation back before accepting it.
7. Record the task and test result.

See `docs/development-workflow.md` and `AGENTS.md`.

## 10. Documentation index

| Document | Purpose |
|---|---|
| `decision-log.md` | Approved decisions and open choices |
| `project-handoff.md` | Current project state and handoff context |
| `AGENTS.md` | Instructions for AI coding agents |
| `architecture.md` | System structure and component boundaries |
| `database.md` | Database schema and persistence rules |
| `api-spec.md` | API contracts |
| `security.md` | Authentication and security requirements |
| `testing-strategy.md` | Test levels and acceptance criteria |
| `development-workflow.md` | Implementation and review process |
| `design.md` | V1 user experience requirements |
| `debugging-journal.md` | Bugs, investigations, and resolutions |

## 11. Scope exclusions

The following are postponed beyond V1:

- Refresh tokens.
- Audio storage.
- AI chat with notes.
- Semantic search.
- Voice commands.
- Folders and tags.
- Sharing.
- Offline synchronization.
- Soft delete.
- Native mobile application.
- MCP exposure of notes.

Do not add these to V1 without an explicit scope decision.

## 12. Project status

**Current phase:** M0 backend foundation implemented (local repository skeleton, environment configuration, PostgreSQL session management, Alembic setup, `GET /health`, and initial unit/integration tests).

**Pending before M0 closure:** Local PostgreSQL connection verification with user-configured `.env`, manual verification, and selecting a hosting provider for early HTTPS deployment.

Milestone dates are targets, not guarantees. Refer to `project-handoff.md` for current progress and next actions.
