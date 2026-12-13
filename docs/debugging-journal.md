# debugging-journal.md

**Purpose:** Maintain a concise, evidence-based record of bugs, investigations, fixes, and verification results during VoiceNotes development.  
**Status:** Draft  
**Last updated:** 2026-12-11  
**Related decisions:** D-011, D-012, D-025, D-026, D-027

---

## 1. How to use this journal

Record significant bugs and unexpected behavior encountered during development.

Each entry should make it possible to understand:

- What failed.
- How the failure was reproduced.
- What evidence was collected.
- What caused the issue.
- What changed to fix it.
- How the fix was verified.

Do not record assumptions as confirmed root causes. Mark unresolved findings as **Under investigation**.

## 2. Entry template

Copy this template for each new issue.

### BUG-[number]: [Short descriptive title]

| Field | Details |
|---|---|
| Date reported | TBD |
| Milestone/task | TBD |
| Status | Open / Under investigation / Fixed / Verified |
| Severity | TBD |
| Affected area | TBD |
| Environment | TBD |

**1. Expected behavior**

What should have happened?

**2. Actual behavior**

What happened instead? Include the exact error message where available.

**3. Reproduction steps**

1. TBD
2. TBD
3. TBD

**4. Evidence**

- Relevant logs:
- Request/response:
- Screenshot or other evidence:
- Test that reproduces the issue:

**5. Investigation**

Record hypotheses and checks. Clearly distinguish confirmed facts from possibilities.

**6. Root cause**

State the confirmed cause, or write **Not confirmed**.

**7. Fix**

Describe the code or configuration change and affected files.

**8. Verification**

- Test command:
- Result:
- Manual verification:
- Regression checks:

**9. Learning / prevention**

What should change in tests, documentation, or development practice to prevent recurrence?

---

## 3. Known risk areas to watch

These are testing and debugging priorities, not claims that bugs have occurred.

| Area | Risk to investigate |
|---|---|
| Note ownership | A query may accidentally expose another user's notes |
| Authentication | Invalid or expired JWTs may be accepted or handled inconsistently |
| Password handling | Plaintext passwords or incorrect hash verification |
| Summary staleness | Title-only edits may incorrectly mark summaries stale |
| AI integrations | Provider failures, timeouts, or unexpected response formats |
| Audio handling | Recordings exceeding the two-minute cap or being persisted accidentally |
| Database | Migration drift, foreign-key behavior, timestamp inconsistencies |
| Pagination | Incorrect totals, duplicate records, or missing records |
| Rate limiting | Limits applied inconsistently across users or endpoints |
| Error responses | Endpoints returning inconsistent error formats |

## 4. Debugging rules

- Reproduce the issue before changing code.
- Capture the full error and relevant context.
- Check the smallest plausible cause first.
- Avoid unrelated refactoring during a bug fix.
- Add a regression test when practical.
- Verify that the fix does not weaken authentication or ownership isolation.
- Never expose secrets, passwords, tokens, or sensitive note content in logs.
- Do not claim a fix is verified until the relevant test or manual check passes.

## 5. Issue index

| ID | Title | Status | Resolution |
|---|---|---|---|
| None yet | No implementation bugs recorded | — | Development has not started |

## 6. Open questions

- Which logging format and library will be used?
- Where will development and production logs be collected?
- What severity classification will be adopted?
- Will issue tracking live in GitHub or another system?

These choices remain TBD. 
