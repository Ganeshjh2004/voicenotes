# VoiceNotes — Decision Log

**Purpose:** Record approved VoiceNotes product and technical decisions, their rationale, alternatives, and consequences.

**Status:** Design baseline — approved decisions
**Last updated:** December 10, 2026
**Related decisions:** D-001–D-027

## Approved decisions

| ID    |   | Decision                                                                                                                                                               | Alternatives considered                                              | Key reason                                                                                                    | Status   | Consequences                                                                                            |
| ----- | - | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- | -------- | ------------------------------------------------------------------------------------------------------- |
| D-001 |   | Web first, mobile second, with one shared backend and database.                                                                                                        | Mobile-first; separate backends.                                     | Web uses the owner's existing skills and provides an easy demo link; shared backend keeps clients consistent. | Approved | Build and deploy the web MVP first. Mobile is a future consumer of the same API.                        |
| D-002 |   | Primary users capture quick thoughts; students are secondary users.                                                                                                    | Students only; professionals/meetings.                               | Short audio keeps scope, cost, and file size small.                                                           | Approved | Optimize V1 around quick capture rather than meeting-management workflows.                              |
| D-004 |   | AI summaries are generated only when requested.                                                                                                                        | Automatic after recording; hybrid.                                   | Controls cost and gives typed and voice notes the same behavior.                                              | Approved | No automatic summary generation during note creation.                                                   |
| D-005 |   | Users can type or record, review/edit transcripts, then save. Audio is not stored; transcription is stateless.                                                         | Store original audio.                                                | Reduces storage, cost, privacy risk, and complexity.                                                          | Approved | Transcription accepts audio and returns text; only note text is persisted.                              |
| D-006 |   | Multi-user support and strict data isolation from day one.                                                                                                             | Add multi-user support later.                                        | Isolation is difficult to retrofit.                                                                           | Approved | Every note operation must enforce ownership.                                                            |
| D-007 |   | Auto cleanup and auto title are removed from V1.                                                                                                                       | Keep them in the core loop.                                          | Keeps V1 simple; AI titles can be added later without a schema change.                                        | Approved | Do not implement automatic cleanup or AI-generated titles.                                              |
| D-008 |   | Title is optional and user-typed; first-line fallback is derived when reading.                                                                                         | First line only; AI-generated title.                                 | No AI cost and user control.                                                                                  | Approved | Store `NULL` when title is empty. Derive fallback in one backend function; do not persist the fallback. |
| D-009 |   | Use application-owned email/password authentication with JWT bearer tokens.                                                                                            | Managed auth (Clerk, Auth0, Firebase); cookie sessions.              | Supports learning goals and one mechanism for web and mobile.                                                 | Approved | Implement authentication in FastAPI. Specific JWT library remains TBD.                                  |
| D-010 |   | Use UUID IDs, return 404 for another user's notes, store summary on the note row, and use simple LIKE search.                                                          | Integer IDs; 403; separate summary table.                            | Avoids easy ID guessing, hides resource existence, and keeps the schema simple.                               | Approved | Note queries must enforce ownership; summary is a note field; search is title/content based.            |
| D-011 |   | Prioritize isolation tests, mock AI APIs, and treat note text as untrusted.                                                                                            | Not applicable.                                                      | Main risks are data leaks and uncontrolled AI cost.                                                           | Approved | Security and isolation tests are mandatory; external AI calls are mocked in automated tests.            |
| D-012 |   | Use three layers: routers → services → models/SQLAlchemy.                                                                                                              | Two layers; full repository pattern.                                 | Testable without repository boilerplate.                                                                      | Approved | Routers never access DB; services never import FastAPI types; ownership filters use one query.          |
| D-013 |   | Use PostgreSQL.                                                                                                                                                        | SQLite; MongoDB.                                                     | Supports concurrent users after deployment and uses one database engine everywhere.                           | Approved | PostgreSQL is the V1 database.                                                                          |
| D-014 |   | Hard-delete notes.                                                                                                                                                     | Soft delete; trash with restore.                                     | Simplest implementation and supports privacy.                                                                 | Approved | Delete permanently removes the note; frontend must confirm deletion.                                    |
| D-015 |   | Track summary staleness with `summary_is_stale` boolean.                                                                                                               | Timestamp comparison; content hash.                                  | Avoids false staleness on title-only edits.                                                                   | Approved | Set stale only when content changes and a summary exists; clear on regeneration.                        |
| D-016 |   | Search both title and content.                                                                                                                                         | Title only.                                                          | Helps distinguish notes with similar titles.                                                                  | Approved | Search query matches either field, case-insensitively.                                                  |
| D-017 |   | Store title as typed and derive fallback on read.                                                                                                                      | Store fallback; store fallback plus flag.                            | Keeps fallback synchronized with content.                                                                     | Approved | Empty title is stored as `NULL`; fallback is not persisted.                                             |
| D-018 |   | Content is required, non-blank, and at most 10,000 characters; title is at most 200 characters.                                                                        | Lenient title-or-content requirement with 50,000 characters; no cap. | Bounds LLM cost and can be relaxed later.                                                                     | Approved | Validate content and title at API level and enforce compatible DB constraints where possible.           |
| D-019 |   | Use the defined `users` and `notes` schema, UUID primary keys, and `ON DELETE CASCADE`.                                                                                | Not applicable.                                                      | Prevents orphaned notes.                                                                                      | Approved | Follow the exact schema in `database.md`; use Alembic migrations.                                       |
| D-020 |   | Use one configurable 24-hour access token; no refresh token in V1.                                                                                                     | Short access token plus refresh token.                               | Saves approximately 4–6 hours; refresh support is needed before mobile.                                       | Approved | Access token lifetime is configurable; refresh tokens are postponed.                                    |
| D-021 |   | Password length 8–128, Argon2id hashing, no composition rules, and generic login error.                                                                                | bcrypt; composition rules.                                           | Prioritizes length over arbitrary composition rules and uses modern password hashing.                         | Approved | Use Argon2id; do not reveal whether email or password was incorrect.                                    |
| D-022 |   | Use limit/offset pagination, default 20, maximum 100, and include total count.                                                                                         | Cursor pagination.                                                   | Simple enough for V1.                                                                                         | Approved | List endpoint accepts `limit` and `offset`; response includes total.                                    |
| D-023 |   | Enforce a two-minute recording cap. Choose the STT provider after a roughly 30-minute spike using the owner's voice samples. English first; Kannada/Hindi best-effort. | One-minute cap; select provider immediately.                         | Cost is nearly equal; provider should be swappable behind an interface.                                       | Approved | Enforce duration server-side. Provider selection remains open until the spike.                          |
| D-024 |   | Use in-process per-user rate limits for login, transcription, and summary.                                                                                             | No limits; DB-backed quotas.                                         | Protects paid endpoints at low effort.                                                                        | Approved | Limits are process-local; deployment scaling implications must be considered.                           |
| D-025 |   | Use consistent error envelope: `{"error":{"code":"...","message":"..."}}`.                                                                                             | FastAPI default `detail` format.                                     | Stable error contract for both clients.                                                                       | Approved | API errors must follow this envelope. Exact error-code catalogue is TBD.                                |
| D-026 |   | Use synchronous SQLAlchemy 2.0 and plain `def` endpoints.                                                                                                              | Async implementation.                                                | Simpler to debug and test at this scale.                                                                      | Approved | Use sync DB sessions and synchronous route handlers.                                                    |
| D-027 |   | Use the specified layered backend folder structure.                                                                                                                    | Flat layout; repository folder.                                      | Enforces layer boundaries.                                                                                    | Approved | Follow the structure documented in `architecture.md`.                                                   |

## Postponed

The following features are explicitly outside V1:

- Refresh tokens.
- Original audio storage and playback.
- AI chat with notes.
- Semantic/vector search.
- Voice commands.
- Folders and tags.
- Sharing.
- Offline sync.
- Soft delete and trash/restore.
- Mobile application (technology to be evaluated after the web MVP).
- Exposing notes through MCP.

## Open items

The following are not approved decisions. Do not assume or silently choose them.

| Item                                               | Status                           |
| -------------------------------------------------- | -------------------------------- |
| Frontend framework: React or Next.js               | TBD                              |
| Frontend language: TypeScript                      | TBD                              |
| Frontend state management                          | TBD                              |
| Frontend routing                                   | TBD                              |
| Browser token storage strategy                     | TBD                              |
| Hosting/deployment provider                        | TBD                              |
| Speech-to-text provider                            | TBD; evaluate in the D-023 spike |
| LLM provider/model for summaries                   | TBD                              |
| JWT library                                        | TBD                              |
| Password hashing library/package for Argon2id      | TBD                              |
| Python version                                     | TBD                              |
| Logging approach                                   | TBD                              |
| CI setup                                           | TBD                              |
| Exact per-user rate-limit thresholds               | TBD                              |
| Exact audio upload size limit and accepted formats | TBD                              |
| Test coverage target                               | TBD                              |
| Exact error-code catalogue                         | TBD                              |

## Decision change policy

Any proposed change to an approved decision must be discussed with the product owner and logged in this file **before implementation**.

A coding agent must not silently reinterpret, replace, or override an approved decision. If a task requires a decision that is not recorded here, mark it TBD and ask the product owner.

