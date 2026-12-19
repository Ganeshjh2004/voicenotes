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
│   │   └── versions/
│   ├── scripts/
│   │   └── check_db.py
│   ├── tests/
│   │   ├── conftest.py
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
JWT_SECRET_KEY=<generate-at-least-32-char-random-secret>
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=1440
```

Do not commit `backend/.env`.

### 4. Authentication & Notes endpoints (M2 & M3)

- `POST /api/v1/auth/register` — Registers a user (email stripped & lowercased, valid format, password 8–128 chars with no composition rules, Argon2id hashed). Returns `201` with `id`, `email`, `created_at` (never `password_hash`), or `409` (`DUPLICATE_EMAIL`) / `422` (`VALIDATION_ERROR`).
- `POST /api/v1/auth/login` — Authenticates email/password and returns `200` with `{"access_token": "...", "token_type": "bearer", "expires_in": 86400}` (configurable via `ACCESS_TOKEN_EXPIRE_MINUTES`), or generic `401` (`INVALID_CREDENTIALS`).
- `GET /api/v1/users/me` — Requires `Authorization: Bearer <access_token>` and returns the authenticated user's public profile (`200`), or `401` (`UNAUTHENTICATED`).
- `POST /api/v1/notes` — Creates a note owned by the authenticated user (`201`). Content is required, non-blank, max 10,000 chars; title is optional, max 200 chars (`NULL` when empty/blank), with first-line `display_title` derived on read.
- `GET /api/v1/notes` — Lists, searches (`q` across title and content, case-insensitive), and paginates (`limit` 1–100 default 20, `offset` >= 0) the authenticated user's notes ordered by `updated_at DESC, id DESC` (`200`).
- `GET /api/v1/notes/{note_id}` — Retrieves an owned note (`200`), returning `404` (`NOTE_NOT_FOUND`) for missing or foreign-owned notes.
- `PATCH /api/v1/notes/{note_id}` — Partially updates `title` and/or `content` on an owned note (`200`). Explicit `"title": null` clears stored `title`; content changes mark an existing summary stale without changing `summary_is_stale` on title-only edits.
- `DELETE /api/v1/notes/{note_id}` — Permanently hard-deletes an owned note (`204 No Content`), returning `404` for missing or foreign-owned notes.
- `POST /api/v1/transcriptions` — Accepts `multipart/form-data` (`file`), validates format, `5 MB` max size, and `120s` max duration in memory (zero disk writes), calls Groq Whisper (`whisper-large-v3`), and returns `{"text": "..."}` without creating a note (`200`).
- `POST /api/v1/notes/{note_id}/summary` — On-demand summary generation for an owned note (`404` if missing/foreign) using Groq GPT-OSS (`openai/gpt-oss-120b`, fallback `openai/gpt-oss-20b`), updates `summary`, `summary_is_stale=false`, and `summary_generated_at` without modifying content/title/`updated_at` (`200`).

All API and validation errors follow the D-025 envelope: `{"error": {"code": "...", "message": "..."}}`.

### 5. Apply Alembic migrations (local database)

From `backend/`:

```powershell
uv run alembic upgrade head
```

Useful Alembic commands:

- Check current revision: `uv run alembic current`
- Roll back one revision: `uv run alembic downgrade -1`
- Roll back all revisions: `uv run alembic downgrade base`

### 6. Verify database connectivity (`scripts/check_db.py`)

Check the default local database (`backend/.env` or `DATABASE_URL`):

```powershell
uv run python scripts/check_db.py
```

Check Neon explicitly for a one-off verification without changing your local development `.env`:

```powershell
uv run python scripts/check_db.py --env-file .env.neon
```

> Never commit `backend/.env` or `backend/.env.neon`. Both are ignored by `.gitignore`.

### 7. Check the health endpoint

Start the FastAPI server from `backend/`:

```powershell
uv run uvicorn app.main:app --reload
```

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

### 8. Run automated tests

From `backend/`:

```powershell
uv run pytest -v
```

`tests/conftest.py` enforces a session-wide guard allowing only `localhost`, `127.0.0.1`, and `::1` database hosts so automated tests never connect to Neon or remote databases.

### 9. Render deployment configuration

VoiceNotes targets **Render** (native Python build, no Docker) with **Neon PostgreSQL** (D-033–D-037):

- **Root Directory:** `backend`
- **Build Command:** `pip install uv && uv sync --frozen --no-dev`
- **Start Command:** `uv run uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path:** `/health`
- **Environment Variables:**
  - `DATABASE_URL`: Neon PostgreSQL connection string (with `?sslmode=require`)
  - `JWT_SECRET_KEY`: Random secret string of at least 32 characters (required in `production`)
  - `JWT_ALGORITHM`: `HS256`
  - `ACCESS_TOKEN_EXPIRE_MINUTES`: `1440` (24 hours)
  - `APP_ENV`: `production`
  - `DEBUG`: `false`
  - `APP_NAME`: `VoiceNotes API`

Frontend framework, STT/LLM providers, rate-limit thresholds, and CI setup remain **TBD**.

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

**Current phase:** M0–M4 backend implemented (health, DB foundation, auth, Notes CRUD, Groq Whisper STT, Groq GPT-OSS summarization, server-side audio validation, and offline mocked tests).

**Next development phase:** Manual verification of M4 (and finalizing D-024 rate-limit thresholds), then M5 (web frontend).

Milestone dates are targets, not guarantees. Refer to `project-handoff.md` for current progress and next actions.
