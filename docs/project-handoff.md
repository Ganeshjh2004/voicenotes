# VoiceNotes — Project Handoff

**Purpose:** Provide the canonical product, architecture, scope, and execution context for everyone working on VoiceNotes.

**Status:** M0–M4 backend implemented (auth, Notes CRUD, Groq adapters, transcription & summarization endpoints, offline mocked tests); awaiting manual verification — per-user rate limiting pending D-024 thresholds  
**Last updated:** December 19, 2026  
**Related decisions:** D-001–D-027, D-033–D-037, D-039–D-040

## 1. Project overview

VoiceNotes is a voice-first note-taking web application.

Users can:
- Type and save notes.
- Record speech and convert it into text.
- Review and edit transcripts before saving.
- Search, edit, and delete their notes.
- Generate AI summaries on demand.

Only text is stored. Original audio is not retained.

**Primary users:** Individuals capturing quick thoughts.  
**Secondary users:** Students who benefit from AI summaries.

**V1 target:** Working, deployed web MVP by January 15, 2027.

Mobile is postponed until after the web MVP. It will eventually use the same backend, database, and versioned API.

## 2. Roles and collaboration

| Role | Responsibility |
|---|---|
| Product owner (user) | Final decision-maker; must understand every line of code and approve implementation. |
| ChatGPT | Mentor, architect, reviewer, and Antigravity prompt writer. |
| Antigravity | AI coding tool that implements small, explicitly requested tasks. |

### Working agreement

1. Work one logical task at a time.
2. Explain the relevant concept before each task.
3. Prepare a focused, ready-to-paste Antigravity prompt.
4. The prompt must specify the goal, relevant decisions, exact files, constraints, acceptance criteria, and tests.
5. The product owner returns Antigravity's diff or output for review.
6. Review implementation against approved decisions before acceptance.
7. Ask the product owner to explain the concept back.
8. Record each task in the AI-assisted SDLC evidence log.
9. Never silently make an undecided product or architecture choice.

## 3. Product workflows

### Typed note

1. User enters an optional title.
2. User enters required note content.
3. User explicitly saves.
4. Backend stores the note.
5. The note appears in the user's notes list.

### Voice note

1. User starts recording.
2. User stops recording or reaches the two-minute limit.
3. Audio is uploaded to the transcription endpoint.
4. Backend returns transcript text.
5. User reviews and edits the transcript.
6. User explicitly saves the note.
7. The saved note appears in the notes list.

Original audio is not stored.

### AI summary

1. User opens a saved note.
2. User explicitly requests a summary.
3. Backend generates and stores the summary on the same note row.
4. Original note content remains unchanged.
5. If note content changes and a summary exists, mark the summary stale.
6. Frontend prompts the user to regenerate it.
7. Regeneration replaces the old summary and clears the stale flag.

## 4. Approved technical decisions

Refer to `decision-log.md` for the full decision history.

| Area | Approved decision |
|---|---|
| Platform | Web first, mobile later |
| Backend | Python, FastAPI |
| Architecture | Routers → Services → Models |
| Database | PostgreSQL |
| ORM | Synchronous SQLAlchemy 2.0 |
| API | Versioned REST API under `/api/v1` |
| Authentication | Email/password and JWT bearer token |
| Token lifetime | Configurable 24 hours; no refresh token in V1 |
| Password hashing | Argon2id |
| IDs | UUID |
| Pagination | Limit/offset; default 20, maximum 100 |
| Search | Case-insensitive search on title or content |
| Note deletion | Hard delete |
| Recording duration | Maximum two minutes, enforced server-side |
| Rate limiting | In-process per-user limits |
| API errors | Consistent error envelope |
| Tests | Isolation tests for every note endpoint; mock external AI providers |

### Important architecture constraints

- Routers never access the database directly.
- Services never import FastAPI types.
- Every note query filters by both `id` and `user_id` in a single query.
- Pydantic schemas are separate from SQLAlchemy models.
- No repository layer in V1.
- No original audio persistence.

## 5. Database summary

Two initial tables:

- `users`
- `notes`

### Users

- UUID primary key.
- Unique lowercase email.
- Password hash.
- UTC creation timestamp.

### Notes

- UUID primary key.
- User foreign key with `ON DELETE CASCADE`.
- Optional typed title.
- Required content.
- Optional summary.
- Boolean summary staleness flag.
- Optional summary generation timestamp.
- UTC creation and update timestamps.

Index: `(user_id, updated_at)`.

All exact column types and constraints are documented in `database.md`.

## 6. V1 API

All endpoints are under `/api/v1`, except `/health`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/register` | Register user |
| POST | `/auth/login` | Authenticate user |
| GET | `/users/me` | Current authenticated user |
| POST | `/notes` | Create note |
| GET | `/notes` | List, search, and paginate notes |
| GET | `/notes/{id}` | Retrieve note |
| PATCH | `/notes/{id}` | Update note |
| DELETE | `/notes/{id}` | Hard-delete note |
| POST | `/transcriptions` | Audio in, transcript out |
| POST | `/notes/{id}/summary` | Generate or regenerate summary |
| GET | `/health` | Application/database health |

Authentication is implemented as a dependency on protected routes, not as a separate endpoint.

### Important API rules

- Notes belong to authenticated users.
- Other users' notes return 404, not 403.
- List endpoint uses `limit` and `offset`.
- Default limit is 20; maximum is 100.
- Response includes total count.
- Error envelope: `{"error":{"code":"...","message":"..."}}`.
- Content must be non-blank and no longer than 10,000 characters.
- Title is optional and no longer than 200 characters.

See `api-spec.md` for detailed contracts.

## 7. Security and testing priorities

Mandatory requirements:

1. Data-isolation tests for every note endpoint.
2. Test that User A cannot read, update, or delete User B's notes.
3. Hash passwords using Argon2id.
4. Use a generic error for incorrect login credentials.
5. Keep secrets in environment variables.
6. Apply rate limits to login, transcription, and summary.
7. Validate audio upload size, format, and duration.
8. Enforce the two-minute limit on the backend.
9. Treat note content as untrusted input.
10. Protect against prompt injection and XSS.
11. Mock STT and LLM integrations in automated tests.

See `security.md` and `testing-strategy.md`.

## 8. Transcription provider evaluation

Provider selection is intentionally postponed.

D-023 requires a roughly 30-minute spike comparing two providers using the product owner's voice samples.

Requirements:
- English first.
- Kannada and Hindi best-effort.
- Provider-specific code must sit behind a replaceable interface.
- Compare accuracy, latency, and cost.
- Do not commit to a provider before the spike.

## 9. Milestones

Dates are tentative and must be adjusted based on actual progress.

| Milestone | Scope | Status |
|---|---|---|
| M0 | Backend skeleton, environment settings, PostgreSQL connection, health endpoint, initial test | Complete |
| Phase 2 | Deployment readiness (Render/Neon config, localhost-only test DB guard, `check_db.py`, `.env.neon` protection) | Complete |
| M1 | SQLAlchemy models (`users`, `notes`) and initial Alembic migration + DB tests | Complete |
| M2 | Registration, login, current-user endpoint and tests | Complete |
| M3 | Notes CRUD, search, pagination and isolation tests | Complete |
| M4 | Transcription and summary endpoints with mocked providers; Groq adapters & validation | Complete (awaiting manual verification; D-024 rate-limit thresholds remain TBD) |
| M5 | Web frontend: auth, notes list, editor, recording, transcript review and summary | Pending |
| M6 | Deployment, stabilization and deployed isolation tests | Pending |

## 10. Postponed features

Not part of V1:

- Refresh tokens.
- Audio storage and playback.
- AI chat with notes.
- Semantic search.
- Voice commands.
- Folders and tags.
- Sharing.
- Offline sync.
- Soft delete and restore.
- Mobile app.
- Exposing notes through MCP.

Do not introduce these features during V1 implementation.

## 11. Scope protection

If the project falls behind, cut in this order:

1. Frontend polish.
2. AI summary.
3. Search.

Never cut:

- Authentication.
- Data isolation.
- Note CRUD.
- Transcription.
- Deployment.

## 12. Open technical decisions

Do not invent these:

- Frontend framework: React or Next.js — TBD.
- TypeScript decision — TBD.
- Frontend state management — TBD.
- Frontend routing — TBD.
- Browser token storage — TBD.
- Hosting provider — Render (D-036) with Neon PostgreSQL (D-034).
- Python version — Python 3.13 with `uv`.
- Speech-to-text provider — Approved (D-040): Groq `whisper-large-v3` (optional `whisper-large-v3-turbo`).
- LLM provider/model — Approved (D-039): Groq `openai/gpt-oss-120b` (fallback `openai/gpt-oss-20b`).
- JWT library — Selected in M2: `PyJWT` (`HS256`).
- Argon2id package/library — Selected in M2: `argon2-cffi`.
- Logging approach — TBD.
- CI setup — TBD.
- Rate-limit thresholds — TBD.
- Accepted audio formats and upload size — `5 MB` (`5,242,880` bytes) and `120` seconds approved (D-040); Groq-supported formats configured in adapter.
- Test coverage target — TBD.

## 13. How to keep this document updated

- Treat this document and `decision-log.md` as canonical project context.
- Update the milestone status when work is completed.
- Record approved product or architecture changes in `decision-log.md` first.
- Reflect approved changes in all affected technical documents.
- Never silently modify a decision to make generated code easier.
- Mark unresolved matters as TBD.
- Keep postponed features out of V1 unless the product owner explicitly changes scope.
