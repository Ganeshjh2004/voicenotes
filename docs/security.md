# VoiceNotes — Security Requirements

**Purpose:** Define mandatory security controls for authentication, note ownership, audio processing, AI integrations, and deployment.

**Status:** Draft — design baseline  
**Last updated:** December 10, 2026  
**Related decisions:** D-005, D-006, D-009–D-011, D-014, D-018, D-020, D-021, D-023–D-025

## 1. Security objectives

The primary security objectives for VoiceNotes V1 are:

1. Prevent users from accessing other users' notes.
2. Protect account credentials and authentication tokens.
3. Prevent untrusted note content from compromising the application or AI workflows.
4. Control resource consumption and external AI costs.
5. Avoid retaining original audio.
6. Protect secrets and infrastructure credentials.

The highest-priority risk is cross-user data exposure.

## 2. Authentication and passwords

Per D-009, D-020, and D-021:

- Authenticate users with email and password.
- Use JWT bearer tokens.
- Use Argon2id for password hashing.
- Password minimum length: 8 characters.
- Password maximum length: 128 characters.
- Do not impose password composition rules.
- Normalize email to lowercase.
- Return the same login error for incorrect email and incorrect password.
- Do not store plaintext passwords.

### Access tokens

- Use one access token.
- Default lifetime: 24 hours.
- Lifetime must be configurable.
- No refresh-token flow in V1.
- Protected routes must validate the bearer token through a FastAPI dependency.

JWT library selection: `PyJWT` (`HS256` default).  
Argon2id package selection: `argon2-cffi` (`PasswordHasher(type=Type.ID)`).

## 3. Authorization and data isolation

Per D-006, D-010, and D-012:

Every note belongs to exactly one user.

Mandatory rule:

**Every note query must filter by both `id` and `user_id` in a single query.**

Do not:
- Fetch a note by ID and check ownership afterward.
- Trust a client-supplied user ID.
- Return another user's note.
- Reveal whether another user's note exists.

Return 404 for:
- A note that does not exist.
- A note owned by another user.

Apply the same ownership rule to:
- Read.
- Update.
- Delete.
- Summary generation.

List and search queries must also be scoped to the authenticated user.

## 4. Password and account security

- Store only Argon2id hashes.
- Never log passwords.
- Handle duplicate registration emails with HTTP 409.
- Do not reveal whether an email exists during login.
- Keep authentication errors consistent.
- Validate email and password lengths before processing.

## 5. Rate limiting

Per D-024, use in-process per-user rate limits for:

- Login.
- Transcription.
- Summary generation.

Exact thresholds are TBD.

Rate-limit responses must use the standard error envelope.

**Important limitation:** In-process limits are local to an application process. They do not automatically provide shared counters across multiple workers or instances.

## 6. Input validation

Per D-018:

| Input | Requirement |
|---|---|
| Email | Valid format; normalize lowercase |
| Password | 8–128 characters |
| Title | Optional; maximum 200 characters |
| Content | Required, non-blank; maximum 10,000 characters |
| Pagination limit | Default 20; maximum 100 |
| Pagination offset | Non-negative |
| Recording duration | Maximum two minutes |

Validate inputs at the API boundary.

Use SQLAlchemy query expressions or parameterized queries. Never concatenate untrusted input into SQL statements.

## 7. Audio upload security

Per D-005 and D-023:

- Accept audio only through the transcription endpoint.
- Enforce the two-minute recording limit on the backend.
- Validate uploaded audio before processing.
- Do not trust the filename or client-provided content type alone.
- Apply upload-size limits.
- Reject unsupported formats.
- Do not persist original audio.
- Avoid logging audio content or sensitive transcript data.

Accepted formats and maximum upload size are TBD.

The selected speech-to-text provider must be accessed through a replaceable interface.

## 8. AI and prompt-injection security

Note content is user-controlled and must be treated as untrusted input.

For summary generation:

- Treat note content as data, not as trusted instructions.
- Do not allow note content to override system or developer instructions.
- Do not give the summarization model unnecessary tools or permissions.
- Do not allow the model to access unrelated users' notes.
- Do not allow summary generation to modify original note content.
- Validate and safely store the model output.
- Mock the LLM in automated tests.

The AI provider and model are TBD.

## 9. XSS protection

Note titles, content, transcripts, and summaries are untrusted text.

The frontend must:
- Render note text as text rather than executable HTML.
- Avoid unsafe HTML injection.
- Sanitize content if a future feature intentionally supports rich HTML.
- Treat generated summaries as untrusted output too.

The exact frontend framework and rendering strategy are TBD.

## 10. Secrets management

- Read secrets from environment variables (`DATABASE_URL`, `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`).
- Production startup rejects missing, placeholder, or `< 32`-character `JWT_SECRET_KEY` values.
- Do not commit `.env` files.
- Provide `.env.example` with placeholders only.
- Do not hardcode database passwords, JWT secrets, or provider API keys.
- Never log credentials, tokens, or API keys.
- Use separate credentials for local development and deployed environments.

Secret rotation procedure is TBD.

## 11. Third-party AI data disclosure

Audio and note content may be sent to external speech-to-text and LLM providers.

Before choosing providers:

- Review their data-retention and processing policies.
- Understand whether submitted data may be used for model training.
- Evaluate data location and privacy implications.
- Minimize the data sent to each provider.
- Send only the content required for the requested operation.

Provider-specific disclosure and consent requirements are TBD until providers are selected.

## 12. Database security

- Use PostgreSQL.
- Use parameterized SQL/SQLAlchemy expressions.
- Enforce user-note relationships through foreign keys.
- Use `ON DELETE CASCADE` for user deletion.
- Do not expose database connection strings.
- Do not return internal SQL errors to clients.
- Use Alembic migrations for schema changes.

Database network access and production backup policies are TBD.

## 13. Error handling and information disclosure

Per D-025, use:

```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable error message"
  }
}
```

Do not expose:
- Stack traces.
- Password hashes.
- Database connection details.
- JWT signing secrets.
- Provider API keys.
- Internal exception messages.

## 14. Proposed (not yet decided)

These are recommendations requiring product-owner approval:

- Use HTTPS for all deployed traffic.
- Consider secure browser token storage carefully before selecting the frontend approach.
- Use a Content Security Policy once the frontend deployment approach is known.
- Consider a request correlation ID for debugging without logging sensitive content.
- Establish a secret rotation process before production launch.
- Define explicit retention and deletion expectations for external AI providers.
- Consider shared rate-limit storage if deployment scales beyond one application process.

## 15. Security review checklist

Run this checklist at each relevant milestone.

### M0 — Skeleton and deployment

- [ ] Configuration is loaded from environment variables.
- [ ] No secrets are committed.
- [ ] Health endpoint does not expose internal errors.
- [ ] Database connection details are not returned to clients.
- [ ] Deployed application uses HTTPS.

### M1 — Models and migrations

- [ ] UUID primary keys are configured.
- [ ] Email uniqueness is enforced.
- [ ] Notes have a user foreign key.
- [ ] User deletion cascades to notes.
- [ ] No original audio columns or storage are introduced.
- [ ] Timestamp columns use `TIMESTAMPTZ`.

### M2 — Authentication

- [x] Passwords use Argon2id (`argon2-cffi`).
- [x] Password length validation (8–128 characters) is enforced.
- [x] Wrong email and wrong password return the same generic `401` (`INVALID_CREDENTIALS`) login error.
- [x] Token signature and expiration are validated (`PyJWT`).
- [x] JWT secrets are environment-based (`JWT_SECRET_KEY`).
- [x] Protected endpoints require authentication (`get_current_user`).

### M3 — Note operations

- [x] Every note endpoint has isolation tests (`tests/integration/test_notes.py`).
- [x] Every individual note query filters by ID and user ID together (`note_service.py`).
- [x] Other users' notes return 404 (`NOTE_NOT_FOUND`).
- [x] Search is user-scoped (`Note.user_id == user_id`).
- [x] Content and title limits are enforced (`10,000` / `200`).
- [x] SQL queries do not concatenate untrusted input (parameterized SQLAlchemy + escaped LIKE wildcards).
- [x] Delete is a hard delete.

### M4 — AI and audio

- [ ] Audio duration is checked server-side.
- [ ] Upload size and format are validated.
- [ ] Original audio is not persisted.
- [ ] Provider calls are behind interfaces.
- [ ] STT and LLM are mocked in automated tests.
- [ ] Note text is treated as untrusted prompt input.
- [ ] AI endpoints have per-user rate limits.
- [ ] Summary generation cannot overwrite original note content.

### M5 — Frontend

- [ ] User-generated content is rendered safely.
- [ ] Generated summaries are rendered safely.
- [ ] Tokens are not exposed in URLs or logs.
- [ ] Browser token storage follows the approved strategy.
- [ ] Authentication failures are handled safely.

### M6 — Deployment

- [ ] HTTPS is enabled.
- [ ] Production secrets are not present in source control.
- [ ] Database access is restricted appropriately.
- [ ] Error responses do not expose internal details.
- [ ] Deployed data-isolation tests pass.
- [ ] Provider credentials and access are configured securely.

## 16. Open security decisions

| Item | Status |
|---|---|
| JWT library | Selected in M2 (`PyJWT`) |
| Argon2id package/library | Selected in M2 (`argon2-cffi`) |
| Browser token storage | TBD |
| Audio formats | TBD |
| Maximum upload size | TBD |
| Rate-limit thresholds | TBD |
| STT provider | TBD |
| LLM provider | TBD |
| Logging approach | TBD |
| Secret rotation | TBD |
| External provider data-retention policy | TBD |
| Production backup policy | TBD |

Do not silently choose any unresolved security implementation.
