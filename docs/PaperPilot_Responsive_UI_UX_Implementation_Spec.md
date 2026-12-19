# PaperPilot Responsive UI/UX Implementation Specification

**Status:** Implementation-ready design specification  
**Product:** PaperPilot research assistant  
**Target:** Existing React/Vite frontend in `webapp/frontend`  
**Reference:** The supplied ChatGPT mobile screenshots are interaction and layout references only. They are not assets to copy.

## 1. Purpose

Redesign PaperPilot’s interface as a focused, polished AI research chat application that works naturally on desktop, tablet, and mobile. Use the supplied ChatGPT references for their conversation-first structure, restrained chrome, persistent composer, and compact navigation. Keep PaperPilot’s own identity, academic research workflow, and evidence-review capabilities.

This document specifies the interface and implementation requirements. It does not authorize changes to authentication, API behavior, research processing, database structures, or stored data.

## 2. Product and user goals

PaperPilot helps a user:

1. Create an account and sign in.
2. Start research by entering a topic.
3. Follow the research job as it searches, selects sources, extracts evidence, validates claims, writes, and assembles a paper.
4. Respond when the evidence gate requires a decision.
5. Review the resulting draft, its quality status, warnings, and references.
6. Download the paper and continue the work through follow-up messages.
7. Return to, delete, or sign out from research conversations.

The redesign must make those tasks clear without making the product look like a generic admin dashboard. The primary experience is a research conversation with its supporting progress, evidence, and manuscript controls.

## 3. Design principles

- **Conversation first:** the current research conversation or the topic composer is the main content of the screen.
- **Research transparency:** progress, evidence limitations, draft quality, and failures are visible and explained in plain language.
- **Progressive disclosure:** history, account actions, research detail, and secondary conversation modes remain available without permanently consuming mobile screen space.
- **Stable controls:** navigation, composer, paper-reader exit, and critical decisions remain easy to locate.
- **Responsive by structure:** desktop, tablet, and phone use appropriate layouts; phone is not a shrunk desktop grid.
- **Brand before imitation:** use PaperPilot’s blue wordmark and visual identity. Borrow common interaction patterns from the references; do not reproduce ChatGPT branding, icons, text, or exact screen styling.
- **No functional regression:** all existing functions and service calls remain intact.

## 4. Visual direction

### 4.1 Brand

- Retain the supplied PaperPilot wordmark and existing brand assets.
- Use PaperPilot blue for primary actions, selected states, links, and active progress.
- Use deep navy for titles and high-priority content.
- Use a calm, light neutral canvas with white reading surfaces and quiet dividers.
- Keep status colors semantically distinct and readable; do not rely on color alone.
- Do not make the logo larger than the task content on small screens.

### 4.2 Surface and typography

- Use one type scale and a small set of consistent font weights.
- Use comfortable line height for conversational content and manuscript text.
- Use restrained card borders, corner radii, and shadows. Reserve elevated cards for meaningful content such as the topic composer, evidence decision, and draft summary.
- Use clear visual distinction among user messages, PaperPilot responses, progress, and manuscript content.
- Avoid oversized empty-state branding, decorative gradients that reduce text contrast, dense nested cards, and decorative UI that competes with the research.

### 4.3 Design tokens

Create and use a shared token set for:

- Brand blue, hover blue, navy, primary text, secondary text, canvas, surface, border, success, warning, and error colors.
- Spacing increments, content widths, sidebar widths, corner radii, elevation, and focus-ring treatment.
- Desktop, tablet, and mobile breakpoints.
- Minimum touch-target sizes and safe-area padding.

Do not scatter one-off colors, spacing values, or competing breakpoint rules throughout multiple stylesheet sections.

## 5. Application information architecture

### 5.1 Signed-out screens

Provide sign-in and account creation as focused forms with:

- PaperPilot branding at a restrained size.
- Clear title and concise supporting text.
- Labeled email and password fields, visible validation, password visibility control, and clear submit state.
- An obvious switch between sign-in and account creation.
- A responsive single-column card with no horizontal scrolling, including on 320px-wide screens.

Preserve the existing email/password authentication requests and session behavior exactly.

### 5.2 Signed-in workspace

The signed-in workspace has three main areas:

1. **Research navigation:** new research, recent conversations, deletion, and account/sign-out.
2. **Conversation workspace:** empty-state topic entry or an active research conversation.
3. **Paper reader:** optional draft-reading surface when a paper is opened.

Do not add bottom tabs for unrelated product areas. PaperPilot currently centers on research conversations; its navigation should reflect that scope.

## 6. Responsive shell

### 6.1 Desktop: 1024px and wider

- Use a persistent left sidebar with a practical width (approximately 240–280px).
- Put the PaperPilot mark, **New research**, recent conversation list, and account/sign-out controls in the sidebar.
- Keep account controls at the bottom of the sidebar.
- Use the rest of the width for the current conversation or empty state.
- Show the paper reader alongside the conversation only when both remain comfortably readable. Otherwise show it as an overlay or full-screen view.
- Give long conversations an independently scrollable content region; keep the application shell at viewport height.
- Keep the conversation line length readable rather than expanding all text across an ultrawide screen.

### 6.2 Tablet: 761–1023px

- Avoid shrinking the desktop sidebar until it starves the conversation.
- Use a collapsible navigation rail or drawer when the available width cannot support the sidebar and conversation together.
- Present the paper reader as an overlay if side-by-side reading would make either surface too narrow.
- Preserve the same navigation and actions available on desktop.

### 6.3 Mobile: 320–760px

- Use one main column. The workspace must not retain a desktop sidebar grid track or leave a blank sidebar-width strip.
- The top bar contains a menu button and a truncated current conversation title where applicable.
- The navigation drawer contains the PaperPilot wordmark, close action, **New research**, recent conversations, delete controls, and account/sign-out pinned at the bottom.
- The drawer opens over the workspace with a backdrop. It closes by close button, backdrop, Escape, selecting a conversation, or starting a new conversation.
- When open, the drawer has dialog semantics, receives keyboard focus, traps Tab focus, and returns focus to its menu button when closed.
- The conversation uses the full content width with safe-area-aware padding.
- Keep the composer above the bottom safe area and the mobile keyboard. It must not hide the last message or require horizontal page scrolling.
- The paper reader is full-screen, independently scrollable, and has a clear close/back action.
- Use touch targets around 44px or larger for primary controls.
- Use natural wrapping for headings, topic text, emails, titles, citations, and URLs. Prevent mid-word wrapping except as a last-resort URL safeguard.

## 7. Screen specifications

### 7.1 Empty research workspace

The empty state should quickly lead to topic entry:

- Show a small PaperPilot mark or wordmark, a concise headline, one explanatory line, and the topic composer.
- Keep vertical spacing balanced. Branding must not push the composer below the fold on typical phones.
- Topic composer includes the existing textarea, 300-character limit, at-least-three-words guidance, validation message, and **Start research** action.
- The primary action spans the available width on narrow screens and is clearly disabled while the request is in progress.
- Preserve the typed topic after validation or service errors.

### 7.2 Recent research navigation

- Show topic title and existing status for each conversation.
- Highlight the active conversation without relying only on color.
- Truncate long topic labels to one or two lines in the drawer while preserving the full label accessibly.
- Keep delete action visually secondary and retain the existing confirmation and disabled-while-processing behavior.
- On mobile, use a vertical list in the drawer, not horizontal scrolling for the primary history navigation.
- Preserve the empty-history and loading-history messages.

### 7.3 Active research conversation

Present the work in a readable sequence:

1. User’s research topic.
2. PaperPilot status and current progress.
3. Any evidence decision, error, or research warnings.
4. Draft summary when available.
5. Follow-up conversation and composer.

User messages and assistant content must be visually distinguishable. Assistant content should read as a response, not as a stack of unrelated dashboard cards. Keep PaperPilot’s progress presentation, but simplify its container and hierarchy.

### 7.4 Progress and status

- Preserve all existing stages, stage names, state values, and update polling.
- Clearly distinguish complete, current, pending, waiting-for-user, and failed states using icon/label plus color.
- Desktop may use a compact two-column stage list if it improves scanning.
- Mobile uses a single-column sequence with labels and status text that do not collide.
- Status copy should remain understandable when the topic title or stage label is long.

### 7.5 Limited-evidence decision

- Explain why a decision is needed and what continuing means.
- Keep both existing actions: stop this run and continue with limited evidence.
- Give each action a clear label and adequate touch target; use a secondary style for stop and a primary style for continue.
- Ensure both actions wrap or stack on mobile without clipping.

### 7.6 Draft summary

- Present title, abstract summary, quality status, **Open paper**, and **Download DOCX** when available.
- Keep review warnings visible but concise.
- Make the entire card readable on mobile; action buttons should stack when necessary.
- Preserve current quality labels and document-download request behavior.

### 7.7 Follow-up composer

- Anchor the composer near the bottom of the conversation, accounting for safe areas and the on-screen keyboard.
- Preserve the existing textarea, send action, busy state, max length, and action modes: auto, question, edit, add evidence, and undo.
- Keep action modes discoverable. On narrow screens they may form a horizontally scrollable chip row with clear affordance, or a compact selectable control; do not silently omit modes.
- Ensure the composer never covers the last message and remains usable while content scrolls.
- Preserve current API request body and idempotency behavior exactly.

### 7.8 Paper reader

- Provide a clean reading surface with title, abstract, keywords, sections, citation markers, and references.
- Use comfortable line length and paragraph spacing. Keep citations visually connected to their content.
- On desktop, use a side panel only when the conversation and paper remain legible; otherwise use an overlay.
- On mobile, use a full-screen reader with close/back, download action, and independent scrolling.
- Long references, DOIs, URLs, and author lists must wrap without page-level horizontal overflow.

### 7.9 Errors, loading, and empty states

- Use visible but calm loading indicators for session checks, history, job start, sending, and paper loading.
- Put validation and service errors near the related control or content.
- Preserve all existing error content and retry paths; do not convert failures into silent states.
- Maintain a clear distinction between no prior research, loading history, and history-fetch failure.

## 8. Functional invariants

The implementation must preserve all of the following without changing their semantics:

- Signup, login, session check, logout, and cookie behavior.
- Conversation list, open conversation, and confirmed deletion.
- New research validation, request method, endpoint, payload, and idempotency key.
- Job polling cadence and status mapping.
- Evidence continue/stop actions and payloads.
- Follow-up action values, message payload, and client message ID.
- Paper retrieval, paper revisions, warnings, quality labels, and DOCX download.
- Keyboard focus behavior for the paper dialog and navigation drawer.

Do not rename status values, alter request endpoints, modify backend assumptions, or fabricate missing paper data.

## 9. Accessibility and interaction details

- Use semantic navigation, headings, buttons, forms, and dialogs.
- Every icon-only control needs an accessible name.
- Provide visible keyboard focus and logical tab order.
- Drawer and paper overlay must close with Escape and have sensible focus entry/return.
- Provide `aria-expanded` and `aria-controls` on the navigation toggle.
- Avoid setting `aria-hidden` on focusable controls that remain reachable.
- Communicate progress and quality in text as well as color.
- Respect `prefers-reduced-motion`.
- Keep text/background contrast legible and touch targets large enough.

## 10. Technical implementation guidance

- Inspect and document the current component and CSS structure before editing.
- Establish a single source of truth for workspace layout and breakpoints. Remove or consolidate conflicting `.workspace`, `.workspace-sidebar`, `.workspace-main`, and media-query declarations rather than adding another ambiguous override at an arbitrary point in `styles.css`.
- Use a clearly named design-system stylesheet or reorganized stylesheet imported in a deterministic order.
- Keep visual components separate where helpful: app shell, navigation drawer, conversation, progress, evidence decision, draft summary, composer, and paper reader.
- Keep state ownership and API calls in the existing React flow unless a refactor is required for accessible navigation.
- Avoid new UI libraries unless there is a demonstrated need; use the existing React/CSS stack.
- Do not add backend endpoints or dependencies for purely visual changes.

## 11. Breakpoints and validation viewports

Review at minimum:

- Phone: 320px, 360px, 390px, 430px, 600px.
- Tablet: 768px and 900px.
- Desktop: 1024px, 1280px, and 1440px.

Validate both portrait and landscape where practical. Specifically verify that a 390px-wide viewport has no 220–260px blank left column and that the main content occupies the full viewport width when the drawer is closed.

## 12. Acceptance criteria

The redesign is complete only when:

1. The mobile workspace is a true single-column layout with no reserved desktop sidebar track.
2. The closed drawer is visually absent and cannot receive focus; the open drawer is aligned, scrollable, and keyboard accessible.
3. Empty state and topic composer fit cleanly at 320–430px without broken words or clipped buttons.
4. Active progress, evidence decision, draft summary, and follow-up remain usable on phones.
5. Paper reader is readable and closable on mobile and suitable for side-by-side reading on large screens.
6. No page-level horizontal overflow appears at any required viewport.
7. Desktop navigation, history, account controls, paper panel, and research actions remain available.
8. Signup/login, create research, progress polling, evidence actions, follow-up, delete, sign out, and download still use the existing behavior.
9. The production frontend build succeeds.
10. Screenshots or visual inspection are reviewed for signed-out, empty, active-job, evidence-gate, completed-paper, and open-drawer states at mobile and desktop sizes.

## 13. Rollout checklist

1. Implement the design in the GitHub-connected upload copy.
2. Review the final CSS cascade and remove obsolete conflicting responsive rules.
3. Build the frontend for production.
4. Visually inspect the acceptance states at the specified viewport sizes.
5. Fix layout and accessibility findings before handoff.
6. Summarize changed files, build result, visual review result, and any remaining limitations.
7. Only then provide the exact commit/push instructions for Railway deployment.
