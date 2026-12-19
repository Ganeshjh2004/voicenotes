# testing-strategy.md

**Purpose:** Define how VoiceNotes V1 is tested to protect data isolation, API correctness, and core user workflows.  
**Status:** Draft  
**Last updated:** 2026-12-10  
**Related decisions:** D-011, D-012, D-018, D-019, D-020, D-021, D-022, D-023, D-024, D-025, D-026

---

## 1. Testing objectives

Testing must establish that:

1. Users can access only their own notes.
2. Authentication and password handling follow the agreed security rules.
3. Note CRUD, search, pagination, and summary-staleness behavior are correct.
4. AI integrations can be tested without calling paid external APIs.
5. The core web workflow works against the deployed HTTPS application.

**Priority:** Data isolation first, then core functionality, then integration and UI behavior.

## 2. Test levels

| Level | What it verifies | External services |
|---|---|---|
| Unit | Individual service functions and business rules | Mocked |
| Integration | Routers, database operations, authentication, and ownership filters | Test PostgreSQL; AI mocked |
| API contract | Request validation, response shapes, status codes, and errors | Test environment |
| End-to-end | Critical user workflows in the web app | Deployed or dedicated test environment |
| Manual | Browser microphone, recording limits, usability, and deployment checks | Real browser and microphone |

## 3. Test environment

- Use a dedicated test database; never run tests against production data.
- Use PostgreSQL for integration tests, consistent with D-013 and D-019.
- Keep AI provider calls mocked in automated tests, as required by D-011.
- Load configuration from environment variables.
- Keep test credentials and secrets separate from development and production.
- Ensure tests clean up created users and notes.

**TBD:** Test database provisioning, Python version, test environment configuration, and CI setup.

## 4. Critical test cases

### 4.1 Authentication

- Registration succeeds with valid credentials.
- Passwords are stored as Argon2id hashes, never plaintext.
- Passwords shorter than 8 or longer than 128 characters are rejected.
- Duplicate email returns `409`.
- Login succeeds with valid credentials.
- Wrong email and wrong password produce the same generic error.
- JWT access token expires according to the configured lifetime.
- Protected endpoints reject missing, invalid, and expired tokens.

### 4.2 Data isolation — highest priority

Create two users, A and B, with separate notes.

| Scenario | Expected result |
|---|---|
| A lists notes | Only A's notes |
| B lists notes | Only B's notes |
| A reads B's note ID | `404` |
| A updates B's note ID | `404`; no change |
| A deletes B's note ID | `404`; no deletion |
| A requests a summary for B's note | `404`; no AI call |
| Unauthenticated user accesses protected endpoint | Rejected |

Every note operation must filter by both note ID and authenticated user ID in the same database query (D-012).

These tests must cover list, read, update, delete, and summary operations. Do not rely only on frontend restrictions.

### 4.3 Notes and validation

- Content is required and cannot be blank.
- Content over 10,000 characters is rejected.
- Title may be omitted or null; maximum length is 200 characters.
- Empty or whitespace-only title follows the agreed first-line fallback behavior.
- Creating, editing, reading, and deleting notes work correctly.
- Search matches both title and content.
- Pagination defaults to 20 and rejects or handles limits above 100 according to the API contract.
- Responses include the total count.
- Deletion is permanent.

### 4.4 Summary behavior

- Summary generation uses a mocked LLM provider in automated tests.
- A successful summary is stored on the note.
- Content edits set `summary_is_stale` only when a summary exists.
- Title-only edits do not mark the summary stale.
- The previous summary remains available while stale.
- Successful regeneration replaces the summary and clears the stale flag.
- A failed AI request does not falsely mark a summary as fresh.
- A request for another user's note is rejected before calling the AI provider.

### 4.5 Transcription

- Valid audio input reaches the mocked transcription provider.
- Invalid or unsupported input is rejected.
- Recording duration is limited to two minutes.
- The response contains transcript text.
- Audio is not persisted.
- Provider failures return the agreed error format.
- Provider-specific implementation remains behind the transcription interface.

**TBD:** Accepted audio formats, upload size limit, and exact validation/error codes.

### 4.6 Rate limiting

- Login, transcription, and summary endpoints enforce per-user limits.
- Requests over the configured threshold are rejected consistently.
- Limits are isolated by user.
- Tests do not assume numerical thresholds until they are decided.

## 5. API contract checks

For each endpoint, verify:

- HTTP method and path.
- Authentication requirement.
- Request validation.
- Success status and response schema.
- Error status and error envelope.
- Ownership enforcement where notes are involved.

Error responses must follow:

`{"error": {"code": "...", "message": "..."}}`

The exact error-code catalogue remains TBD.

## 6. End-to-end critical workflows

1. Register and log in.
2. Create a note by typing.
3. Record audio, receive a transcript, review/edit it, and save the note.
4. View, edit, search, and delete a note.
5. Request a summary and view it.
6. Edit note content and verify the stale-summary state.
7. Log in as another user and verify the first user's notes are inaccessible.

The browser microphone workflow must be checked over HTTPS.

## 7. Test execution

- Backend uses `pytest` under `backend/tests/unit` and `backend/tests/integration`, managed with `uv` and Python 3.13.
- `backend/tests/conftest.py` enforces a session-wide guard allowing only `localhost`, `127.0.0.1`, and `::1` database hosts.
- M3 coverage includes unit tests (`tests/unit/test_notes.py`) and local PostgreSQL integration/isolation tests (`tests/integration/test_notes.py`) covering CRUD validation, case-insensitive search, pagination/tie-break ordering, hard delete, summary staleness rules, and cross-user 404 isolation across all five note endpoints.
- M4 coverage includes unit tests for AI provider interfaces, Groq STT/summarizer adapters, fallback/retry/error mapping, provider factory (`tests/unit/test_ai_providers.py`), `Settings` defaults/validation (`tests/unit/test_config.py`), in-memory audio container/duration validation including streaming WebM (`tests/unit/test_audio_validation.py`), and local PostgreSQL integration/isolation tests for `POST /api/v1/transcriptions` and `POST /api/v1/notes/{id}/summary` (`tests/integration/test_ai_endpoints.py`). All automated tests run completely offline. Optional live verification lives in `backend/scripts/check_groq.py` (never run by `pytest`).
- Run all backend tests from `backend/` with `uv run pytest -v`.

**TBD:** Browser automation framework, coverage target, CI pipeline, and test data strategy.

## 8. Definition of done

A task is ready for acceptance when:

- Its relevant automated tests pass.
- New behavior has appropriate tests.
- Existing tests still pass.
- Data-isolation implications have been reviewed.
- AI calls are mocked in automated tests.
- Manual checks are completed when browser or microphone behavior is involved.
- Any known gaps are recorded rather than silently ignored.

## 9. Test evidence record

For each task, record:

| Field | Record |
|---|---|
| Task | What behavior changed |
| Tests added/updated | Test names or files |
| Execution | Exact command used |
| Result | Pass/fail and relevant output |
| Manual checks | What was checked, if applicable |
| Gaps | Known untested behavior |
| Acceptance | Accepted or needs changes |

This record supports the project's AI-assisted development and review process.

## 10. Open decisions

- Python version and dependency versions.
- Test database provisioning.
- Coverage target.
- Browser end-to-end testing framework.
- CI provider and pipeline.
- Rate-limit thresholds.
- Audio formats and upload-size limit.
- Exact API error-code catalogue.
