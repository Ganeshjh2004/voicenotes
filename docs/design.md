# design.md

**Purpose:** Define the V1 user experience and interaction requirements for the VoiceNotes web application.  
**Status:** Draft  
**Last updated:** 2026-12-10  
**Related decisions:** D-001, D-002, D-004, D-005, D-007, D-008, D-018, D-023

---

## 1. Design goals

VoiceNotes is a voice-first note-taking application for quickly capturing thoughts.

The V1 experience should prioritize:

- Fast access to note capture.
- A clear choice between typing and recording.
- Transcript review and editing before saving.
- User-controlled summary generation.
- Simple note browsing and editing.
- Minimal interaction complexity.

The first release is a web application. Mobile is a future consumer of the shared backend (D-001).

## 2. Primary user workflow

```mermaid
flowchart TD
    A[Open VoiceNotes] --> B{Authenticated?}
    B -->|No| C[Register or log in]
    C --> D[Notes home]
    B -->|Yes| D
    D --> E[Choose capture method]
    E -->|Type| F[Write note]
    E -->|Record| G[Record audio]
    G --> H[Transcribe]
    H --> I[Review and edit transcript]
    F --> J[Save note]
    I --> J
    J --> K[View note]
    K --> L{Request summary?}
    L -->|Yes| M[Generate summary]
    L -->|No| N[Continue editing or browsing]
    M --> N
```

## 3. Core screens

### 3.1 Authentication

Provide:

- Registration form.
- Login form.
- Email and password inputs.
- Clear validation and generic login failure messaging.
- Loading and error states.

Authentication uses the agreed email/password and JWT approach (D-009, D-020, D-021).

### 3.2 Notes home

Provide:

- A clear new-note action.
- A list of the authenticated user's notes.
- Note title and useful date information.
- Search across title and content.
- Pagination controls or an equivalent interaction for limit/offset pagination.
- Empty, loading, and error states.

The first-line title fallback must be displayed when no custom title exists (D-008, D-017).

### 3.3 Note capture and editor

Provide:

- A text-entry path.
- A recording path.
- A visible recording state and elapsed duration.
- A clear indication of the two-minute recording limit.
- A transcript review/edit step after transcription.
- An optional title field.
- A save action.
- Validation feedback for blank content and length limits.

Audio is not stored; the transcript is what the user reviews and saves (D-005).

### 3.4 Note detail

Provide:

- Editable title and content.
- Save/update feedback.
- Delete action with a confirmation step.
- Summary section.
- A user-triggered generate-summary action.
- A visible stale-summary state when content changes after summary generation.

Summary generation is optional and user-initiated (D-004). A title-only edit must not make a summary stale (D-015).

## 4. Interaction states

Every core screen should account for:

| State | Expected behavior |
|---|---|
| Loading | Indicate that an operation is in progress |
| Empty | Explain what the user can do next |
| Success | Confirm the completed action |
| Validation error | Explain what needs correction |
| Network/server error | Show a useful message and allow retry where appropriate |
| Unauthorized | Redirect to or request authentication |
| Not found | Show a clear unavailable-note state |

Prevent duplicate submissions while an operation is in progress.

## 5. Recording experience

The recording interaction should make these states clear:

1. Ready to record.
2. Recording in progress.
3. Recording stopped or completed.
4. Transcription in progress.
5. Transcript ready for review.
6. Transcription failed.

The two-minute cap is a product constraint (D-023). Exact visual treatment and browser compatibility behavior remain to be designed.

## 6. Summary experience

- Do not generate a summary automatically.
- Let the user explicitly request one.
- Show progress while generation is running.
- Display the generated summary when successful.
- If note content changes, retain the old summary but indicate that it is stale.
- Let the user request regeneration.

These behaviors follow D-004 and D-015.

## 7. Responsive behavior

The web UI should be usable on desktop and mobile-sized browser viewports.

**Proposed (not yet decided):**

- Use a single-column capture layout on narrow screens.
- Keep primary capture actions easy to reach.
- Avoid requiring hover interactions for essential actions.

Specific breakpoints and layout rules remain TBD.

## 8. Accessibility and usability

**Proposed (not yet decided):**

- Use semantic form controls and buttons.
- Provide labels for all inputs.
- Ensure keyboard navigation for primary workflows.
- Make focus states visible.
- Do not rely on color alone to communicate errors or stale summaries.
- Provide text labels alongside recording-state icons.
- Check contrast and text sizing.

Formal accessibility target and testing standard remain TBD.

## 9. Visual design system

The following are not yet approved:

- Brand colors and typography.
- Component library.
- Icon set.
- Spacing scale.
- Border, radius, and shadow conventions.
- Light/dark theme support.
- Frontend framework and styling approach.

Do not select a design system or component library without approval.

## 10. Explicit V1 exclusions

Do not design V1 around:

- AI chat with notes.
- Folders or tags.
- Sharing and collaboration.
- Offline synchronization.
- Voice commands.
- Automatic cleanup.
- Automatic AI-generated titles.
- Mobile-native application behavior.

These features are postponed; see the decision log and project handoff.

## 11. Open design decisions

- Frontend framework: React or Next.js.
- TypeScript usage.
- Routing and state management.
- Component and styling libraries.
- Browser token storage strategy.
- Final screen layouts and visual identity.
- Responsive breakpoints.
- Accessibility target.
- Recording behavior across supported browsers.
