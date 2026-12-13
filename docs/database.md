# VoiceNotes — Database Design

**Purpose:** Define the VoiceNotes V1 PostgreSQL schema, column types, constraints, relationships, indexes, and persistence rules.

**Status:** Draft — design baseline  
**Last updated:** December 10, 2026  
**Related decisions:** D-008, D-010, D-013, D-015, D-016, D-017, D-018, D-019, D-022, D-026

## 1. Database overview

VoiceNotes V1 uses PostgreSQL with synchronous SQLAlchemy 2.0.

The initial schema contains exactly two tables:

- `users`
- `notes`

Every note belongs to one user. A user can own multiple notes.

Original audio is not stored. Transcription returns text, which is saved only after the user reviews and submits it.

AI summaries are stored on the same note row as the original note content.

## 2. Entity relationship diagram

```mermaid
erDiagram
    USERS ||--o{ NOTES : owns

    USERS {
        UUID id PK
        VARCHAR email UK
        VARCHAR password_hash
        TIMESTAMPTZ created_at
    }

    NOTES {
        UUID id PK
        UUID user_id FK
        VARCHAR title
        TEXT content
        TEXT summary
        BOOLEAN summary_is_stale
        TIMESTAMPTZ summary_generated_at
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }
```

## 3. Table definitions

### 3.1 `users`

| Column | PostgreSQL type | Nullable | Constraints/default |
|---|---|---|---|
| `id` | UUID | No | Primary key |
| `email` | VARCHAR | No | Unique; stored lowercase (`CHECK (email = lower(email))`) |
| `password_hash` | VARCHAR | No | Argon2id password hash |
| `created_at` | TIMESTAMPTZ | No | UTC creation timestamp |

### 3.2 `notes`

| Column | PostgreSQL type | Nullable | Constraints/default |
|---|---|---|---|
| `id` | UUID | No | Primary key |
| `user_id` | UUID | No | Foreign key to `users.id`, `ON DELETE CASCADE` |
| `title` | VARCHAR(200) | Yes | User-typed title; NULL when empty |
| `content` | TEXT | No | Non-blank; maximum 10,000 characters |
| `summary` | TEXT | Yes | Generated only on explicit request |
| `summary_is_stale` | BOOLEAN | No | Default `FALSE` |
| `summary_generated_at` | TIMESTAMPTZ | Yes | Time of successful summary generation |
| `created_at` | TIMESTAMPTZ | No | UTC creation timestamp |
| `updated_at` | TIMESTAMPTZ | No | UTC last-update timestamp |

## 4. Constraints and relationships

### Primary keys

Both tables use UUID primary keys.

### User email

- Must be unique.
- Must be stored in lowercase (`ck_users_email_lowercase`: `CHECK (email = lower(email))`).
- Must not be NULL.
- ORM normalization strips surrounding whitespace and lowercases before persistence; registration must also normalize consistently.

### Password hash

- Store only the Argon2id hash.
- Never store the plaintext password.
- Password length validation is handled at the API boundary.

### Note ownership

- `notes.user_id` references `users.id`.
- `user_id` is required.
- Deleting a user cascades to their notes.

### Content and title

- Content is required.
- Content must not be blank.
- Maximum content length is 10,000 characters.
- Title is optional.
- Maximum title length is 200 characters.
- An empty title is stored as NULL.

## 5. Title fallback behavior

Per D-008 and D-017:

- Store only the title entered by the user.
- If the user does not enter a title, store NULL.
- When reading a note, derive a display title from the first line of content.
- Implement the fallback in one backend function.
- Do not write the derived title back into the database.

The database stores source data, not presentation-derived fallback values.

## 6. Summary and staleness behavior

Summary generation is optional and user-triggered.

Fields:

- `summary`
- `summary_is_stale`
- `summary_generated_at`

Rules:

1. Before summary generation, `summary` is NULL.
2. After successful generation, store the summary and generation timestamp.
3. Set `summary_is_stale` to FALSE after successful generation.
4. When note content changes and a summary exists, set `summary_is_stale` to TRUE.
5. When only the title changes, do not mark the summary stale.
6. Keep the old summary when it becomes stale.
7. A successful regeneration replaces the previous summary.
8. Never modify original note content during summary generation.

## 7. Indexes

Required index:

| Table | Index | Purpose |
|---|---|---|
| `notes` | `(user_id, updated_at)` | Efficient user-scoped note listing and ordering |

Additional indexes beyond those implied by primary-key and unique constraints are TBD.

## 8. Search behavior

Per D-010 and D-016:

- Search title and content.
- Use case-insensitive matching.
- Use simple SQL LIKE-based matching initially.
- Search only notes belonging to the authenticated user.

Conceptually:

`title ILIKE search_pattern OR content ILIKE search_pattern`

The user ownership condition must be combined in the same query.

Do not concatenate untrusted search input into SQL strings.

## 9. Pagination

Per D-022:

- Use limit/offset pagination.
- Default limit: 20.
- Maximum limit: 100.
- Include total matching note count in the response.
- Pagination must be scoped to the authenticated user.

## 10. Validation at API and database levels

| Rule | API validation | Database enforcement |
|---|---|---|
| UUID identifiers | Validate path/body values | UUID column and primary key |
| Email required | Yes | NOT NULL |
| Email lowercase | Normalize before saving | ORM `@validates("email")` + DB `CHECK (email = lower(email))` (`ck_users_email_lowercase`) |
| Email unique | Validate and handle conflict | UNIQUE |
| Password length 8–128 | Yes | Store only hash |
| Title max 200 | Yes | VARCHAR(200) |
| Empty title becomes NULL | Normalize before saving | Nullable column |
| Content required | Yes | NOT NULL |
| Content non-blank | Yes | API validation; optional DB CHECK constraint |
| Content max 10,000 | Yes | Exact DB enforcement TBD |
| User ownership | Authenticated-user dependency and scoped query | Foreign key |
| Summary stale flag | Service logic | BOOLEAN NOT NULL DEFAULT FALSE |

## 11. Timestamp policy

All timestamp columns use PostgreSQL `TIMESTAMPTZ`.

- Store timestamps in UTC.
- Use timezone-aware Python datetime values.
- `created_at` is set when a record is created.
- `updated_at` changes when the note is updated.
- `summary_generated_at` changes only after successful summary generation.

The exact timestamp default mechanism (database-generated or application-generated) is TBD.

## 12. Migrations

Use Alembic for database schema migrations.

Rules:

1. Do not create tables automatically at application startup.
2. Every schema change must have a migration.
3. Migrations must be reviewable and version-controlled.
4. Do not modify an already-applied production migration to change schema history.
5. Test migrations against a PostgreSQL test database.
6. Keep schema changes consistent with SQLAlchemy models.

## 13. Data isolation

Every note read, update, and delete must be scoped to the authenticated user.

Critical rule:

Every note query filters by both `id` and `user_id` in a single query.

Do not:
- Fetch a note using only its ID and check ownership afterward.
- Trust a client-supplied `user_id`.
- Return another user's note.
- Return 403 when the note belongs to another user.

Return 404 for missing notes and notes owned by other users.

## 14. Proposed (not yet decided)

The following are recommendations, not approved decisions:

- Add database CHECK constraints for non-blank content and maximum content length.
- Use `gen_random_uuid()` or application-generated UUIDs consistently; exact generation location is TBD.
- Use a database-generated UTC timestamp default for creation timestamps.
- Add an explicit database constraint to prevent a stale flag without an existing summary, if compatible with the chosen update behavior.

These proposals require review before implementation.

## 15. Open items

| Item | Status |
|---|---|
| UUID generation location | Application-generated (`uuid.uuid4`) in SQLAlchemy ORM |
| Exact CHECK constraints | TBD |
| Timestamp generation mechanism | Application UTC (`datetime.now(timezone.utc)`) + DB `func.now()` |
| Additional indexes | TBD |
| SQLAlchemy model naming and relationship conventions | Implemented (`User`, `Note` with `user`/`notes`) |
| Alembic environment configuration | Configured in `backend/migrations/env.py` using `get_settings()` |

Do not add tables or columns without product-owner approval.
