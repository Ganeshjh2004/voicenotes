# VoiceNotes — API Specification

**Purpose:** Specify the VoiceNotes V1 HTTP API, authentication requirements, request and response contracts, validation, and error behavior.

**Status:** Draft — design baseline  
**Last updated:** December 10, 2026  
**Related decisions:** D-005, D-006, D-008–D-010, D-015–D-018, D-020–D-025, D-026

## 1. API conventions

| Property | Specification |
|---|---|
| Base path | `/api/v1` |
| Health endpoint | `/health` |
| Protocol | HTTPS in deployed environments |
| API style | REST |
| Normal request/response format | JSON |
| Audio upload | Multipart form data |
| Authentication | JWT bearer token |
| Database | PostgreSQL |
| Pagination | Limit/offset |
| Error format | Consistent error envelope |

All endpoints except `/health` are under `/api/v1`.

## 2. Authentication

Protected endpoints require:

`Authorization: Bearer <access_token>`

Authentication is implemented as a FastAPI dependency on protected routes. It is not a separate endpoint.

Access token:
- Default lifetime: 24 hours.
- Lifetime is configurable.
- No refresh-token endpoint or refresh-token flow in V1.

Registration and login are public.

## 3. Common validation rules

| Field | Rule |
|---|---|
| Email | Required, valid email format, normalized to lowercase |
| Password | Minimum 8, maximum 128 characters |
| Title | Optional, maximum 200 characters |
| Content | Required, non-blank, maximum 10,000 characters |
| Page size | Default 20, maximum 100 |
| Offset | Non-negative integer |
| Recording duration | Maximum 2 minutes |

Empty title must be stored as `NULL`.

The first-line title fallback is derived when reading a note by one backend function. It is not stored in the database.

## 4. Standard error response

Per D-025, errors use:

```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable error message"
  }
}
```

All application and validation errors returned by the API must follow this envelope.

## 5. Endpoint specifications

### 5.1 Register

**Method:** POST  
**Path:** `/api/v1/auth/register`  
**Authentication:** Not required

Request body:

```json
{
  "email": "user@example.com",
  "password": "example-password"
}
```

Validation:
- Email must be valid, with surrounding whitespace stripped and normalized to lowercase.
- Password length must be 8–128 characters (no composition rules).
- Password must be hashed using Argon2id.
- Duplicate email must return 409.

Successful response: **201 Created**

```json
{
  "id": "UUID",
  "email": "user@example.com",
  "created_at": "2026-12-10T10:00:00Z"
}
```

Errors:
- 409 (`DUPLICATE_EMAIL`): Duplicate email.
- 422 (`VALIDATION_ERROR`): Invalid request (invalid email format or password outside 8–128 characters).

### 5.2 Login

**Method:** POST  
**Path:** `/api/v1/auth/login`  
**Authentication:** Not required

Request body:

```json
{
  "email": "user@example.com",
  "password": "example-password"
}
```

Successful response: **200 OK**

```json
{
  "access_token": "JWT_TOKEN",
  "token_type": "bearer",
  "expires_in": 86400
}
```

Rules:
- Verify password against Argon2id hash.
- Strip surrounding whitespace and normalize email to lowercase consistently.
- Use the same generic `401` (`INVALID_CREDENTIALS`) error response with `WWW-Authenticate: Bearer` for incorrect email and incorrect password.
- Token lifetime defaults to 24 hours (`ACCESS_TOKEN_EXPIRE_MINUTES=1440`, `expires_in=86400`).
- Per-user login rate limiting is planned per D-024 (thresholds remain TBD).

Errors:
- 401 (`INVALID_CREDENTIALS`): Incorrect email or password.
- 422 (`VALIDATION_ERROR`): Invalid request payload.

### 5.3 Get current user

**Method:** GET  
**Path:** `/api/v1/users/me`  
**Authentication:** Required

Successful response: **200 OK**

```json
{
  "id": "UUID",
  "email": "user@example.com",
  "created_at": "2026-12-10T10:00:00Z"
}
```

Errors:
- 401 (`UNAUTHENTICATED`): Missing, malformed, expired, or invalid bearer token, or deleted user.

### 5.4 Create note

**Method:** POST  
**Path:** `/api/v1/notes`  
**Authentication:** Required

Request body:

```json
{
  "title": "Meeting idea",
  "content": "Discuss the new project approach."
}
```

Rules:
- Title is optional (`NULL` when omitted, null, or whitespace-only).
- Content is required and non-blank.
- Content maximum is 10,000 characters.
- Title maximum is 200 characters.
- `user_id` comes from the authenticated user, never from client input.

Errors:
- 401 (`UNAUTHENTICATED`): Missing or invalid bearer token.
- 422 (`VALIDATION_ERROR`): Invalid or missing content, or title/content exceeding max length.

Successful response: **201 Created**

```json
{
  "id": "UUID",
  "title": "Meeting idea",
  "display_title": "Meeting idea",
  "content": "Discuss the new project approach.",
  "summary": null,
  "summary_is_stale": false,
  "summary_generated_at": null,
  "created_at": "2026-12-10T10:00:00Z",
  "updated_at": "2026-12-10T10:00:00Z"
}
```

`display_title` is the title returned for presentation. When stored `title` is NULL, derive it from the first line of content.

### 5.5 List notes

**Method:** GET  
**Path:** `/api/v1/notes`  
**Authentication:** Required

Query parameters:

| Parameter | Required | Default | Rule |
|---|---|---|---|
| `q` | No | None | Case-insensitive search in title or content |
| `limit` | No | 20 | 1–100 |
| `offset` | No | 0 | Non-negative |

Example:

`GET /api/v1/notes?q=meeting&limit=20&offset=0`

Successful response: **200 OK**

```json
{
  "items": [
    {
      "id": "UUID",
      "title": null,
      "display_title": "First line of the note",
      "content": "First line of the note\nAdditional content",
      "summary": null,
      "summary_is_stale": false,
      "summary_generated_at": null,
      "created_at": "2026-12-10T10:00:00Z",
      "updated_at": "2026-12-10T10:00:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

Rules:
- Only return notes belonging to the authenticated user.
- Search both title and content (`q`, case-insensitive; empty/whitespace `q` returns all owned notes).
- Order newest updated first (`updated_at DESC, id DESC` for deterministic ties).
- Include total matching note count.
- Apply pagination (`limit` 1–100 default 20; `offset` >= 0 default 0) after filtering.

Errors:
- 401 (`UNAUTHENTICATED`): Missing or invalid bearer token.
- 422 (`VALIDATION_ERROR`): Invalid `limit` or `offset` parameter.

### 5.6 Get note

**Method:** GET  
**Path:** `/api/v1/notes/{id}`  
**Authentication:** Required

Successful response: **200 OK**

Returns the note response shape defined under Create note.

Rules:
- Query by both note ID and authenticated user ID in one query.
- Return 404 (`NOTE_NOT_FOUND`) for missing notes and notes owned by another user.

Errors:
- 401 (`UNAUTHENTICATED`): Missing or invalid bearer token.
- 404 (`NOTE_NOT_FOUND`): Note not found or owned by another user.
- 422 (`VALIDATION_ERROR`): Invalid UUID path parameter.

### 5.7 Update note

**Method:** PATCH  
**Path:** `/api/v1/notes/{id}`  
**Authentication:** Required

Request body:

```json
{
  "title": "Updated title",
  "content": "Updated note content."
}
```

PATCH permits partial updates: omitting `title` or `content` preserves the stored value, while an explicit `"title": null` (or whitespace-only title) clears stored `title` to `NULL`. Empty PATCH payloads and `"content": null` are rejected with `422`.

Rules:
- Query by note ID and authenticated user ID in one query.
- Title may be changed independently.
- Content must remain non-blank and no longer than 10,000 characters.
- Title must not exceed 200 characters.
- If content actually changes and a summary exists, set `summary_is_stale` to TRUE.
- A title-only edit must not mark the summary stale.
- No-op requests do not needlessly bump `updated_at`.
- Do not replace the stored title with the derived fallback.
- Immutable fields (`id`, `user_id`, `summary`, `summary_is_stale`, `summary_generated_at`, `created_at`, `updated_at`) cannot be modified by clients.

Successful response: **200 OK**

Returns the updated note response shape.

Errors:
- 401 (`UNAUTHENTICATED`): Missing or invalid bearer token.
- 404 (`NOTE_NOT_FOUND`): Note not found or owned by another user.
- 422 (`VALIDATION_ERROR`): Empty PATCH body, null/blank content, oversized title/content, or invalid UUID.

### 5.8 Delete note

**Method:** DELETE  
**Path:** `/api/v1/notes/{id}`  
**Authentication:** Required

Rules:
- Hard delete.
- Query by note ID and authenticated user ID in one query.
- Do not expose whether another user's note exists.

Successful response: **204 No Content** (empty body)

Errors:
- 401 (`UNAUTHENTICATED`): Missing or invalid bearer token.
- 404 (`NOTE_NOT_FOUND`): Note not found or owned by another user.
- 422 (`VALIDATION_ERROR`): Invalid UUID path parameter.

Frontend must ask for confirmation before deletion.

### 5.9 Transcribe audio

**Method:** POST  
**Path:** `/api/v1/transcriptions`  
**Authentication:** Required

Request content type:

`multipart/form-data`

Field:

`file`: audio file

Successful response: **200 OK**

```json
{
  "text": "The transcribed note text."
}
```

Rules:
- Maximum recording duration: `120` seconds (enforced server-side in memory before calling Groq).
- Maximum upload size: `5 MB` (`5,242,880` bytes); streaming read capped at `max_audio_bytes + 1` bytes.
- Accepted content types: Groq-supported formats (`flac`, `mp3`, `mp4`, `mpeg`, `mpga`, `m4a`, `ogg`, `wav`, `webm`), verified against actual container structure.
- Process audio strictly in memory (no `SpooledTemporaryFile` or temporary disk files; `InMemoryMultipartRoute` parses `multipart/form-data` in memory with streaming byte caps before FastAPI invokes Starlette's `MultiPartParser`).
- Do not store original audio and do not create a note automatically.
- Return transcript text only (`{"text": "..."}`).
- Empty or whitespace-only transcripts are rejected with `422` (`EMPTY_TRANSCRIPT`).
- Per-user transcription rate limiting (D-024) is deferred until thresholds are approved; endpoint wiring preserves a clean FastAPI dependency hook.
- STT provider: Groq `whisper-large-v3` (optional `whisper-large-v3-turbo`, D-040).
- English first; Kannada and Hindi best-effort.

Errors:
- 401 (`UNAUTHENTICATED`): Missing or invalid bearer token.
- 413 (`AUDIO_TOO_LARGE`): Upload exceeds configured byte limit (`5 MB` default).
- 415 (`UNSUPPORTED_AUDIO_FORMAT`): Content type not in supported audio formats.
- 422 (`VALIDATION_ERROR` / `INVALID_AUDIO` / `AUDIO_TOO_LONG` / `EMPTY_TRANSCRIPT`): Missing file, corrupt/unreadable audio, duration > `120s`, or no speech detected.
- 429 (`AI_RATE_LIMIT_EXCEEDED`): Provider rate/quota limit exceeded (forwards safe integer `Retry-After` header when provided).
- 502 (`TRANSCRIPTION_FAILED`): Malformed or rejected provider response.
- 503 (`TRANSCRIPTION_UNAVAILABLE`): Provider unavailable or unconfigured.
- 504 (`TRANSCRIPTION_TIMEOUT`): Provider request timed out.

### 5.10 Generate or regenerate summary

**Method:** POST  
**Path:** `/api/v1/notes/{id}/summary`  
**Authentication:** Required

Request body: None required.

Rules:
- Query the note by both ID and authenticated user ID in one query (`404 NOTE_NOT_FOUND` before calling AI if missing or foreign).
- Generate only when explicitly requested.
- Never modify original note content, title, `created_at`, or `updated_at` (atomic Core `UPDATE` preserves `updated_at`).
- Store summary on the same note row; failures never overwrite an existing summary or stale flag.
- On successful generation, set `summary_is_stale` to `false` and update `summary_generated_at`.
- Replace an older summary on successful regeneration.
- Primary model `openai/gpt-oss-120b`, fallback `openai/gpt-oss-20b` only on model unavailability, `max_completion_tokens=1000`, `reasoning_effort="low"`, `include_reasoning=False` (D-039).
- Per-user summary rate limiting (D-024) is deferred until thresholds are approved; endpoint wiring preserves a clean FastAPI dependency hook.

Successful response: **200 OK**

```json
{
  "id": "UUID",
  "summary": "A concise summary of the note.",
  "summary_is_stale": false,
  "summary_generated_at": "2026-12-10T10:30:00Z"
}
```

Errors:
- 401 (`UNAUTHENTICATED`): Missing or invalid bearer token.
- 404 (`NOTE_NOT_FOUND`): Note not found or owned by another user.
- 422 (`VALIDATION_ERROR`): Invalid UUID path parameter.
- 429 (`AI_RATE_LIMIT_EXCEEDED`): Provider rate/quota limit exceeded (forwards safe integer `Retry-After` header when provided).
- 502 (`SUMMARY_FAILED`): Empty, oversized, malformed, or rejected provider response.
- 503 (`SUMMARY_UNAVAILABLE`): Provider/model unavailable or unconfigured.
- 504 (`SUMMARY_TIMEOUT`): Provider request timed out.

### 5.11 Health

**Method:** GET  
**Path:** `/health`  
**Authentication:** Not required

Successful response: **200 OK**

```json
{
  "status": "healthy",
  "database": "connected"
}
```

If the database is unavailable, return an appropriate non-200 response without exposing credentials, stack traces, or internal exception details.

## 6. HTTP status code summary

| Status | Meaning | Use |
|---|---|---|
| 200 | OK | Successful reads, login, updates, transcription, summary |
| 201 | Created | Registration and note creation |
| 204 | No Content | Successful note deletion |
| 401 | Unauthorized | Missing or invalid authentication |
| 404 | Not Found | Missing resource or another user's note |
| 409 | Conflict | Duplicate email |
| 413 | Payload Too Large | Upload exceeds configured size limit |
| 415 | Unsupported Media Type | Unsupported audio type |
| 422 | Unprocessable Entity | Request validation failure |
| 429 | Too Many Requests | Rate limit exceeded |
| 500 | Internal Server Error | Unexpected application failure |
| 503 | Service Unavailable | Dependency unavailable, such as database |

## 7. Proposed (not yet decided): error codes

These are candidate error codes, not an approved catalogue.

| Candidate code | Possible use |
|---|---|
| `VALIDATION_ERROR` | Invalid request fields |
| `INVALID_CREDENTIALS` | Incorrect login details |
| `UNAUTHENTICATED` | Missing or invalid token |
| `NOTE_NOT_FOUND` | Note unavailable to current user |
| `DUPLICATE_EMAIL` | Registration email already exists |
| `RATE_LIMIT_EXCEEDED` | Per-user rate limit reached |
| `AUDIO_TOO_LONG` | Recording exceeds two minutes |
| `AUDIO_TOO_LARGE` | Upload exceeds size limit |
| `UNSUPPORTED_AUDIO_FORMAT` | Unsupported audio format |
| `TRANSCRIPTION_FAILED` | Provider transcription failure |
| `SUMMARY_FAILED` | Summary generation failure |
| `DATABASE_UNAVAILABLE` | Database health check failure |

Exact error codes and message wording must be approved before implementation.

## 8. Open API details

| Item | Status |
|---|---|
| Exact error-code catalogue | TBD |
| Exact audio formats | Groq-supported audio MIME types (`flac`, `mp3`, `mp4`, `mpeg`, `mpga`, `m4a`, `ogg`, `wav`, `webm`) |
| Maximum audio upload size | Approved (D-040): `5 MB` (`5,242,880` bytes) |
| Audio duration validation implementation | Implemented in `app/services/audio_validation.py` (`wave` + `mutagen` + bounded pure-Python WebM EBML parser, strictly in memory) |
| Exact STT provider | Approved (D-040): Groq `whisper-large-v3` (optional `whisper-large-v3-turbo`) |
| Exact LLM provider/model | Approved (D-039): Groq `openai/gpt-oss-120b` (fallback `openai/gpt-oss-20b`) |
| Summary response shape beyond listed fields | Implemented per §5.10 (`id`, `summary`, `summary_is_stale`, `summary_generated_at`) |
| PATCH behavior for explicit null title | Implemented in M3 (`"title": null` clears stored title to `NULL`; omitted `title` preserves value) |
| Exact rate-limit thresholds | TBD (D-024 — not yet enforced in M4) |

Do not invent these details during implementation. Ask the product owner when a task requires them.
