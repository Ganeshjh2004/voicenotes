# development-workflow.md

**Purpose:** Define the repeatable workflow for building, reviewing, testing, and accepting VoiceNotes V1 changes.  
**Status:** Draft  
**Last updated:** 2026-12-10  
**Related decisions:** D-011, D-012, D-026, D-027

---

## 1. Working principles

- The user is product owner and final decision-maker.
- ChatGPT acts as mentor, architect, prompt writer, and reviewer.
- Antigravity is the code-writing tool.
- The user must understand the code being accepted, not merely rely on generated output.
- The latest approved decisions and repository documentation are the source of truth.
- Implement one logical task at a time.
- Do not silently resolve TBD items or introduce unapproved architecture changes.

## 2. Task lifecycle

Each task follows this sequence:

1. **Select one task:** Identify the smallest useful unit of work within the current milestone.
2. **Explain:** Review the concept, purpose, relevant architecture, and applicable decisions.
3. **Prepare prompt:** Write a ready-to-paste Antigravity prompt for that task only.
4. **Implement:** User runs the prompt in Antigravity.
5. **Inspect:** User shares the diff, changed files, and tool output.
6. **Review:** Check implementation against decisions, constraints, acceptance criteria, and tests.
7. **Verify:** User runs the specified test command and reports the result.
8. **Understand:** User explains the key implementation choices back in their own words.
9. **Accept or revise:** Accept only after review and verification; otherwise issue a focused correction prompt.
10. **Record:** Add a concise task record to the development history.

## 3. Antigravity prompt requirements

Every implementation prompt must include:

- Task goal and scope.
- Relevant decision IDs.
- Relevant documentation to read.
- Exact files to create or modify, where known.
- Architecture and coding constraints.
- Explicit exclusions.
- Acceptance criteria.
- Test command or verification steps.
- Instruction to report changed files, implementation summary, tests run, and unresolved questions.

Prompts must not ask Antigravity to implement multiple unrelated tasks.

If a required choice is TBD, Antigravity must ask rather than assume.

## 4. Code review checklist

Review every change for:

- Alignment with the approved architecture and decisions.
- Correct separation of routers, services, and models/SQLAlchemy.
- No database access directly inside routers.
- No FastAPI types imported into services.
- Ownership filtering on every note query.
- Input validation and consistent error responses.
- Secrets and credentials kept out of source control.
- Appropriate tests, including failure cases.
- No unrelated refactoring or unapproved dependencies.
- Readability and the user's ability to explain the code.

## 5. Testing and acceptance

A task is not complete merely because Antigravity reports success.

Before acceptance:

- Inspect the actual diff.
- Check that the relevant tests exist.
- Run the specified test command.
- Review failures rather than ignoring or suppressing them.
- Perform manual checks when needed.
- Record the result and any remaining gaps.

Data-isolation tests receive priority (D-011).

## 6. Task record

Maintain a concise record for each completed task:

| Field | Description |
|---|---|
| Task | The problem or behavior being addressed |
| AI recommendation | Antigravity's proposed implementation |
| User review | Questions, changes, or concerns raised |
| Final implementation | What was actually accepted |
| Test result | Command, pass/fail, and relevant evidence |

This record provides evidence of the AI-assisted software development lifecycle.

## 7. Decision and documentation changes

- Record approved architectural or product changes in `decision-log.md`.
- Assign a new decision ID; do not silently rewrite an old decision.
- Update affected documentation when a decision changes.
- Keep unapproved suggestions under **Proposed (not yet decided)**.
- If documentation conflicts with the latest approved decision, stop and clarify before implementation.
- Update `project-handoff.md` when the project state or next milestone changes.

## 8. Time management

Available development time is approximately 1–2 hours per day, alongside a separate daily DSA commitment.

Therefore:

- Prefer small tasks that can be reviewed and tested in one session.
- Avoid broad prompts that produce large, difficult-to-review diffs.
- Prioritize backend foundations and data isolation before polish.
- Keep the January 15, 2027 web MVP deadline visible.
- If behind schedule, apply the agreed scope cuts rather than weakening authentication, isolation, CRUD, transcription, or deployment.

## 9. Proposed (not yet decided)

- Use a consistent branch and commit naming convention.
- Require a clean test run before merging changes.
- Add automated linting and formatting after the language/tooling choices are settled.

These workflow details are suggestions, not approved technical decisions.

## 10. Open items

- Git branching strategy.
- Commit message convention.
- Pull request requirements.
- Formatter and linter.
- CI provider and required checks.
- Exact test commands after project setup.
