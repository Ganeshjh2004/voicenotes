# VoiceNotes — AI Coding Agent Instructions

**Purpose:** Establish mandatory instructions for Antigravity and other AI coding agents working on VoiceNotes.

**Status:** Draft — based on approved project decisions  
**Last updated:** December 10, 2026  
**Related decisions:** D-001–D-027

## 1. Project summary

VoiceNotes is a voice-first note-taking web application.

Users can type notes or record speech, review and edit the transcript, and save text. Users can request AI summaries separately.

V1 is a deployed web MVP. Mobile is a future client of the same shared backend and API.

The product owner makes all final decisions and must understand the implementation.

## 2. Source of truth

Before starting any task, read:

1. `README.md`
2. `docs/project-handoff.md`
3. `docs/decision-log.md`
4. The relevant technical document for the task.

The latest approved decisions in `docs/decision-log.md` take precedence over assumptions in generated code or older notes.

If documentation conflicts:
- Do not silently choose one version.
- Identify the conflict.
- Ask the product owner.

If a requirement is not decided, mark it TBD and ask.

## 3. Architecture rules

Follow D-012 and D-027.

Use three layers:

**Routers → Services → Models/SQLAlchemy**

Mandatory boundaries:

- Routers handle HTTP requests, validation integration, dependencies, and responses.
- Routers must never access the database directly.
- Services contain business logic.
- Services must never import FastAPI types.
- Models represent SQLAlchemy database entities.
- Pydantic schemas must be separate from SQLAlchemy models.
- Use synchronous SQLAlchemy 2.0.
- Use plain `def` endpoints, not `async def`.
- Do not introduce a repository layer in V1.

**Critical ownership rule:**

Every note query must filter by BOTH `id` AND `user_id` in a single database query.

Never fetch a note by ID first and check ownership afterward.

Return 404 when a note does not belong to the authenticated user.

## 4. Code conventions

- Keep functions small and responsibilities clear.
- Prefer explicit code over clever abstractions.
- Use type annotations where practical.
- Keep configuration in environment-based settings.
- Keep secrets out of source code.
- Keep Pydantic request/response schemas separate from SQLAlchemy models.
- Use Alembic for schema migrations.
- Use UUID identifiers.
- Use UTC timestamps with PostgreSQL `timestamptz`.
- Use the consistent error envelope from D-025:

  `{"error": {"code": "...", "message": "..."}}`

- Follow the approved folder structure in `docs/architecture.md`.
- Explain unfamiliar or non-obvious implementation choices.

## 5. Database rules

Follow `docs/database.md` and D-019.

Initial tables:
- `users`
- `notes`

Do not add tables or columns without approval.

Other rules:
- Email must be stored lowercase and unique.
- Passwords must never be stored in plaintext.
- Notes belong to users through a foreign key.
- User deletion cascades to their notes.
- Note deletion is a hard delete.
- Title is optional and stored as typed; empty title is `NULL`.
- Derive the first-line title fallback on read in one backend function.
- Do not persist the derived fallback.
- Content is required, non-blank, and at most 10,000 characters.
- Title is at most 200 characters.
- Summary is stored on the note row.
- Summary staleness is tracked by `summary_is_stale`.
- Title-only edits must not mark a summary stale.

## 6. Authentication and security

Follow `docs/security.md`.

- Use email/password authentication.
- Hash passwords using Argon2id.
- Password length: minimum 8, maximum 128 characters.
- Do not add password composition rules.
- Return the same login error for an incorrect email or password.
- Use JWT bearer authentication.
- Access token lifetime: configurable, default 24 hours.
- Do not implement refresh tokens in V1.
- Apply authentication dependencies to protected routes.
- Keep secrets in environment variables.
- Never log passwords, tokens, API keys, or database credentials.
- Do not expose another user's notes.
- Treat note text as untrusted input.
- Consider prompt injection and XSS risks.

Do not choose undecided libraries, token-storage strategies, or deployment providers without approval.

## 7. AI and audio rules

- Never store original audio in V1.
- Transcription must be stateless: audio in, text out.
- Maximum recording duration is two minutes.
- Enforce duration on the backend.
- Keep speech-to-text behind a replaceable interface.
- The production provider is TBD until the D-023 spike.
- English is first priority; Kannada and Hindi are best-effort.
- Mock speech-to-text in automated tests.
- Mock the LLM in automated tests.
- Generate summaries only on explicit user request.
- Never let summary generation modify original note content.
- When content changes and a summary exists, set `summary_is_stale = true`.
- Clear the stale flag when a new summary is successfully generated.

## 8. What NOT to do

Do not:

- Store or persist original audio.
- Concatenate SQL strings to construct queries.
- Skip parameterized queries or SQLAlchemy query expressions.
- Log secrets or sensitive credentials.
- Skip tests.
- Skip ownership filters.
- Return 403 for another user's note.
- Add unapproved features or dependencies.
- Add refresh tokens in V1.
- Introduce a repository layer without approval.
- Use asynchronous SQLAlchemy or async endpoints.
- Add AI chat, semantic search, sharing, folders, tags, or mobile functionality to V1.
- Invent missing API behavior or database fields.
- Rewrite unrelated files.
- Generate the entire application in one task.

## 9. Mandatory testing requirements

Follow `docs/testing-strategy.md`.

- Every note endpoint requires data-isolation tests.
- Test User A attempting to access User B's notes.
- Test create, list, read, update, and delete behavior.
- Mock STT and LLM providers.
- Test authentication and invalid credentials.
- Test content and title validation.
- Test pagination boundaries.
- Test the standard error envelope.
- Test summary staleness when content changes.
- Test that title-only edits do not mark summaries stale.

Never claim a test passed unless it was actually executed.

Report the exact command and actual result.

## 10. Commands

Do not invent commands. Confirm the actual project setup before running them.

| Action | Command |
|---|---|
| Create virtual environment | TBD |
| Install dependencies | TBD |
| Run backend | TBD |
| Run all tests | TBD |
| Run unit tests | TBD |
| Run integration tests | TBD |
| Run migrations | TBD |
| Apply migrations | TBD |

## 11. Task execution protocol

For every task:

1. Read relevant documentation.
2. State the task goal and affected files.
3. Identify relevant decision IDs.
4. Implement only the requested logical unit.
5. Add or update tests.
6. Run the required tests.
7. Report files changed.
8. Explain important implementation decisions.
9. Report actual test results.
10. List unresolved questions and assumptions.

Do not proceed to another milestone without product-owner approval.

## 12. When unsure

**Ask instead of guessing.**

If a requirement, library, configuration value, API contract, or design decision is missing:
- Mark it TBD.
- Explain why it matters.
- Offer alternatives and tradeoffs.
- Wait for the product owner's decision.

The goal is maintainable, understandable code that follows the approved VoiceNotes design—not the largest amount of generated code.
