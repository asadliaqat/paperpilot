# PaperPilot Web App MVP Requirements

**Document status:** Draft for requirements review  
**Version:** 0.1  
**Date:** 18 November 2026  
**Product:** PaperPilot  
**Phase:** First web application release

## 1. Purpose of this document

This document defines the first, deliberately limited web application phase for PaperPilot. It records the agreed product direction, the minimum user-facing behavior, the expected backend responsibilities, and the conditions that will make the first release acceptable.

The document is intended to guide interface design, API design, data modeling, implementation, and later verification. It is not a claim that the existing command-line pipeline is already ready for concurrent web use. The web integration must adapt the pipeline to authenticated, asynchronous, per-user jobs.

The requirements are written so that the product can be built in small steps. Items marked **Open decision** need an explicit choice before the affected implementation begins. Items marked **Assumption** are proposed defaults for planning and can be changed.

## 2. Product summary

PaperPilot is a web application that lets a signed-in user enter a research topic and receive a generated, citation-bearing research paper based on sources found by the existing Python research pipeline. The app presents the process in a familiar conversational layout, shows the run's progress, provides the finished paper and its references, and allows the user to download a DOCX file and reopen prior research results.

The first release is not a general-purpose chatbot. Its conversation interface supports the research-generation flow only. It does not provide general question answering, paper editing, or research-plan configuration in this phase.

## 3. Product goals

1. Require an account before a user can start or view research.
2. Make the existing research pipeline usable through a clear web interface instead of a terminal.
3. Keep users informed while a long research run is processing.
4. Present citations and references with the generated paper.
5. Make the DOCX output downloadable from the user's authenticated session.
6. Save each user's research history and prevent access to another user's records.
7. Communicate errors, limited evidence, and unresolved quality checks honestly.

## 4. Scope of the first release

### 4.1 Included

- Email-and-password account registration, sign-in, and sign-out.
- A PaperPilot-branded, ChatGPT-inspired conversational workspace.
- A new research conversation initiated by entering one topic.
- Topic validation and a clear notice when input is invalid or the existing search is English-focused.
- Automatic execution of the current research pipeline without a plan approval step.
- Basic progress and warning display while the pipeline runs.
- Minimal user response when the existing evidence gate requires a decision to continue with limited evidence.
- Display of the generated paper, in-text citations, and reference list.
- Clear display of whether automated checks passed or the result needs human review.
- DOCX download for a completed paper.
- Per-user saved history, with the ability to reopen a previous research result.
- Secure API access, user-data ownership checks, and server-side provider secrets.

### 4.2 Explicitly not included in this phase

These features must not be added to the first release unless the product owner changes the scope:

- User-supplied source entry by DOI, URL, or upload.
- PDF or other file uploads.
- A source selection/review interface that lets users add or remove search results.
- Research-plan preview, editing, or approval before starting the pipeline.
- Advanced research controls such as year range, source count, discipline, language, or citation-style selection.
- Editing or rewriting paper sections inside the app.
- General-purpose follow-up chat or open-ended assistant behavior.
- Collaboration, sharing, comments, roles, or team workspaces.
- Voice, image generation, external integrations, or mobile native applications.
- User-managed API keys.
- A guarantee that each generated result is publication-ready or error-free.

## 5. Users and access rules

### 5.1 User

The first release has one product role: a registered user. There is no administrator interface or role-based collaboration requirement in this phase.

### 5.2 Ownership

- Each conversation, job, paper, progress record, and downloadable artifact belongs to exactly one user.
- Every API read, update, and download must verify the authenticated user's ownership of the requested record.
- Guessing or changing an identifier must not allow a user to read another user's data.
- A signed-out visitor may access the registration and sign-in screens only. Research endpoints and saved results require authentication.

## 6. User journey

1. The visitor opens PaperPilot and sees sign-up and sign-in choices.
2. The user creates an account using an email address and password, or signs in to an existing account.
3. After successful authentication, the user reaches the research workspace.
4. The workspace shows a new-research prompt and the user's recent research history.
5. The user enters a topic and starts research.
6. The server validates the topic, creates a conversation and job, and queues the pipeline run.
7. The interface shows the job status and pipeline progress. If a limited-evidence decision is required, it shows the decision and waits for the user's response.
8. When the pipeline finishes, the interface displays the paper, citations, references, quality status, and DOCX download action.
9. The research result appears in the user's history and can be reopened later.
10. The user signs out; protected pages and files are no longer available until the user signs in again.

## 7. Interface requirements

### 7.1 Visual and interaction direction

- Use a familiar chat-based layout: navigation/history on the left and the active research conversation in the main area.
- Use PaperPilot's own name, logo, colors, and typography. The app may follow general interaction patterns but must not use ChatGPT branding or imply that it is ChatGPT.
- Keep the first release desktop-friendly and responsive enough to use on a narrow screen. Mobile-specific features are out of scope.
- Keep user input, system progress, warnings, and final output visually distinguishable.
- Use plain language for progress and errors. Do not expose stack traces, raw provider responses, API keys, or internal file paths.
- Keep controls labeled and keyboard-operable. Focus must remain visible, form errors must be associated with their fields, and status updates must be accessible to assistive technology.

### 7.2 Sign-up screen

The sign-up screen must contain:

- Email input.
- Password input, with a show/hide control.
- Password confirmation input, with a show/hide control.
- A submit button with an in-progress state while registration is being processed.
- A link to the sign-in screen.
- Inline validation messages for missing or malformed values, password policy failures, and already-registered email addresses.
- A success state that moves the user into the authenticated app.
- A generic failure message for unexpected registration errors, with a retry path.

### 7.3 Sign-in screen

The sign-in screen must contain:

- Email and password inputs.
- A show/hide password control.
- A submit button with an in-progress state.
- A link to the sign-up screen.
- A generic invalid-credentials message that does not disclose whether an email exists.
- A visible signed-in state after successful authentication.

**Open decision:** Email verification and password reset were discussed as possible account features but were not accepted into this MVP scope. Decide whether either is required before implementing account recovery or email delivery.

### 7.4 Research workspace

The authenticated workspace must include:

- PaperPilot product identity.
- A **New research** action.
- A list of the user's recent research conversations, ordered by most recently updated.
- A main conversation area with a clear empty state when no conversation is selected.
- A topic input area and a submit control.
- A visible sign-out action.
- A loading state while history is being retrieved.
- An empty-history state that invites the user to start the first research run.
- An error state if the history cannot be loaded, with a retry action.

No search, archive, rename, sharing, or deletion controls are required in this release.

### 7.5 Topic input

- The user submits one research topic as plain text.
- The topic input must not be empty or whitespace-only.
- To match the current pipeline, the initial constraint is at least 3 words and at least 10 characters.
- The initial maximum is 300 characters. The interface must reject overlength text with a clear message rather than silently changing the user's topic.
- Submitting a valid topic creates a new conversation and one research job.
- Disable duplicate submission while the request is being accepted; repeated clicks must not create duplicate jobs.
- On success, clear or lock the submitted topic field for that run and display the user's topic as the first conversation message.
- On failure to create a job, keep the topic available and show a retry action.
- If the topic appears mostly non-English, show a non-blocking notice that the current search setup primarily searches English-language sources.

### 7.6 Progress view

- Display the job's current state and an understandable progress indicator.
- Show the named pipeline stages in a compact form: search, relevance, select, extract, evidence gate, claims, validation, outline, writing, checks, citations, assembly, and report.
- Each stage must be visibly pending, running, completed, waiting for user input, or failed.
- Display user-safe progress messages and warnings returned by the backend.
- Do not claim a stage completed until the backend has persisted its completion.
- Preserve and reload progress after refresh or sign-out/sign-in.
- Show the start time, elapsed time when available, and the last update time.
- Use a polling interval or server-push mechanism defined by the implementation; updates must not require a full page reload.
- If updates stop temporarily, show the last known state and a reconnecting/retry indication rather than falsely marking the job failed.

### 7.7 Limited-evidence decision

The existing pipeline can pause at its evidence gate and ask whether to continue with limited evidence. The web app must replace the terminal prompt with a small in-conversation decision:

- Show a short explanation that the evidence threshold was not met and summarize the returned counts/reasons when available.
- Provide **Continue with limited evidence** and **Stop this run** actions.
- Keep the job in a waiting state until the user chooses.
- Continue only after the user explicitly chooses to continue.
- If the user stops, record the decision and end the job with a clear status. Do not present an incomplete paper as a completed result.

This is not a general plan approval feature; it is the web equivalent of a decision already required by the current pipeline.

### 7.8 Completed paper view

- Display the title, abstract, keywords, sections, in-text citations, and references returned by the pipeline.
- Preserve the citation numbering used by the reference list.
- Make citation markers navigable to their matching references where the interface supports it.
- Show the quality status prominently: **Passed automated checks** or **Draft — needs review**.
- If unresolved checks exist, show a concise warning and the issue summary returned by the pipeline.
- Do not hide warnings because the job reached the report/export stage.
- Provide a **Download DOCX** action only when a valid artifact is available.
- If the DOCX export fails, keep the paper view available and show that download failed; allow retry if the artifact can safely be regenerated.
- Show the completion date/time and topic.

The app must not describe automated checks as proof of publication quality. The existing report says citations and source support still require human review.

### 7.9 History and reopening

- Show each user's own research conversations in reverse chronological order.
- Each history row should include the topic or generated title, creation/last-update time, and a compact job status.
- Selecting a row opens the saved conversation and its most recent job result/progress.
- A page refresh must not create a new research job.
- A history item whose job failed must reopen to its failure details and last known progress, not an empty conversation.
- The first release requires reopening; it does not require rerunning or resuming failed jobs.

### 7.10 Sign-out

- A signed-in user can sign out from the workspace.
- On sign-out, invalidate the server-side session/token as applicable and clear client-side authenticated state.
- After sign-out, navigating to a protected route must return the user to sign-in.
- Signing out must not delete jobs or interrupt a job already running.

## 8. Functional requirements

### 8.1 Authentication and accounts

- **AUTH-001:** The system shall allow a visitor to create an account with an email address and password.
- **AUTH-002:** Email addresses shall be normalized consistently and unique in the account store.
- **AUTH-003:** Passwords shall be stored only as secure password hashes; plaintext passwords shall never be persisted or logged.
- **AUTH-004:** The system shall allow a registered user to sign in with the registered email and password.
- **AUTH-005:** The system shall allow a signed-in user to sign out.
- **AUTH-006:** The system shall protect all research, history, progress, result, and artifact endpoints with authentication.
- **AUTH-007:** Invalid credentials shall produce a generic response that does not reveal account existence.
- **AUTH-008:** Registration and sign-in forms shall validate required values on both client and server.
- **AUTH-009:** Authentication failures and rate-limited requests shall be communicated without exposing internal details.
- **AUTH-010:** The application shall not store provider API credentials in browser storage or return them to the browser.

### 8.2 Conversations and job creation

- **JOB-001:** An authenticated user shall be able to submit a topic and create one research conversation and one associated job.
- **JOB-002:** The server shall validate topic length and word count before queueing work.
- **JOB-003:** The system shall assign unguessable identifiers to conversations, jobs, and artifacts.
- **JOB-004:** The system shall prevent accidental duplicate job creation caused by repeated form submission or network retry.
- **JOB-005:** The API shall return promptly after accepting a job; it shall not hold the initial HTTP request open for the entire research run.
- **JOB-006:** The worker shall use the topic and server-side pipeline settings to call the existing Python pipeline.
- **JOB-007:** The user shall not be able to change advanced pipeline settings in this phase.
- **JOB-008:** The job shall be associated with its owner before work begins.
- **JOB-009:** Each run shall have persisted status and stage information sufficient to reload the interface after navigation or refresh.

### 8.3 Pipeline progress and decisions

- **PIPE-001:** The backend shall record each pipeline stage transition and a timestamp.
- **PIPE-002:** The backend shall expose a user-safe current status and progress message to the owning user.
- **PIPE-003:** The worker shall not rely on terminal input for any user decision.
- **PIPE-004:** When the evidence gate requests a decision, the job shall move to a waiting state and expose the decision choices to the interface.
- **PIPE-005:** A continue decision shall be associated with the authenticated user and the specific waiting job.
- **PIPE-006:** A stop decision shall mark the run as stopped/incomplete and preserve its status/history.
- **PIPE-007:** Provider rate limits, missing text, insufficient evidence, model failures, and validation failures shall be represented as warnings or failures according to whether a result can safely continue.
- **PIPE-008:** The system shall not fabricate sources, metadata, results, citations, or quality status to make a run appear successful.
- **PIPE-009:** A pipeline exception shall be logged server-side with a correlation/job ID and shown to the user as a safe, actionable message.
- **PIPE-010:** If the run reaches a paper with unresolved quality issues, the result shall remain available and be marked as needing review when the pipeline reports that status.

### 8.4 Paper and artifact delivery

- **PAPER-001:** The system shall persist the generated paper and reference list for the owning user.
- **PAPER-002:** The result view shall render the paper structure and references returned by the pipeline without silently dropping sections or references.
- **PAPER-003:** In-text citation identifiers shall map to the matching reference entries.
- **PAPER-004:** The interface shall show `passed`, `draft_needs_review`, or another safe status returned by the backend; it shall not infer success merely from job completion.
- **PAPER-005:** The system shall generate or retain a DOCX artifact for completed paper output.
- **PAPER-006:** Only the owning authenticated user shall be able to download the artifact.
- **PAPER-007:** Artifact responses shall use an appropriate document content type and a user-friendly filename.
- **PAPER-008:** If export fails, the paper text and report status shall remain accessible where available.
- **PAPER-009:** A result with incomplete references or unresolved evidence checks shall carry the corresponding warning into the web view and download metadata/text when available.

### 8.5 History

- **HIST-001:** The system shall list only conversations owned by the authenticated user.
- **HIST-002:** The list shall be ordered by most recent update, newest first.
- **HIST-003:** Each row shall include enough information to identify the research run without opening it: topic/title, date, and status.
- **HIST-004:** The system shall retrieve a selected conversation, job status, progress, and result for the owner.
- **HIST-005:** Reopening a conversation shall never launch another pipeline run.
- **HIST-006:** If history retrieval fails, the interface shall show a retry action and shall not replace stored history with an empty state.

## 9. Job and stage status model

### 9.1 User-facing job statuses

The backend may use more detailed internal states, but the first interface should map them to these states:

| User-facing status | Meaning |
|---|---|
| Queued | Accepted and waiting for the worker |
| Running | A pipeline stage is executing |
| Waiting for you | The evidence gate needs a user choice |
| Completed | Paper assembled and automated checks passed according to the pipeline |
| Draft needs review | Paper is available, but quality checks remain unresolved |
| Stopped | User chose not to continue at the evidence gate |
| Failed | The run could not produce a usable paper or encountered an unrecoverable error |

### 9.2 Pipeline stage states

Each stage is one of `pending`, `running`, `done`, `waiting_for_user`, or `failed`. The first release displays the stages in execution order, using readable labels. The current pipeline order is search, relevance, select, extract, gate, claims, validate, outline, write, check, cite, assemble, and report.

### 9.3 Status consistency

- Job status, stage status, quality status, and error details are distinct fields.
- `completed` does not automatically mean publication-ready.
- `draft_needs_review` is not a pipeline failure if a paper was assembled; it is a usable draft with warnings.
- A failed stage must not be displayed as completed.
- Status updates must be persisted before being sent to the interface.

## 10. Data requirements

The following is a logical model. Exact MongoDB collection layout can be decided during implementation, provided ownership and retrieval requirements remain satisfied.

### 10.1 User record

- Internal user ID.
- Normalized email address with a unique index.
- Password hash and algorithm/version metadata as required by the authentication library.
- Account creation time and last successful sign-in time.
- Account/session state needed to enforce sign-in and sign-out.
- Never store plaintext passwords, provider keys, or authentication tokens in ordinary logs.

### 10.2 Conversation record

- Conversation ID and owner user ID.
- Display title or topic.
- Created and updated timestamps.
- Associated research job ID.
- Conversation messages or a reference to message records.
- Minimal status summary for history display.

For this MVP, one research conversation is associated with one research job. General follow-up chat and multiple reruns inside one conversation are out of scope.

### 10.3 Research job record

- Job ID, owner user ID, and conversation ID.
- Submitted topic as accepted by server-side validation.
- Job status and current stage.
- Per-stage status and timestamps.
- User-safe progress messages and warnings.
- Evidence-gate decision and decision timestamp when applicable.
- Pipeline quality status and issue summary.
- References/source metadata necessary to render the paper.
- Generated paper data or a secure reference to it.
- DOCX artifact metadata and private storage location.
- Created, started, last-updated, and finished timestamps.
- Internal correlation information for support/debugging, kept out of the public response when sensitive.

### 10.4 Persistence and retention

- A completed or failed job must remain available after app restart.
- MongoDB shall be the source of truth for web-visible account, conversation, job, and status data.
- Existing local JSON session files may be used internally during migration, but they must not be treated as globally accessible web records.
- An artifact must be stored outside public static directories and served only after authorization.
- **Open decision:** Retention duration and user-requested deletion behavior have not yet been specified.

## 11. API requirements (logical contract)

The API is a JSON HTTP API. Route names below are illustrative; the implemented names may differ while preserving these actions and security rules.

### 11.1 Account actions

- `POST /auth/signup` — create an account.
- `POST /auth/login` — establish an authenticated session.
- `POST /auth/logout` — end the authenticated session.
- `GET /auth/me` — return the current user's safe profile/session status.

### 11.2 Conversation and research actions

- `GET /conversations` — list the current user's recent conversations.
- `POST /research-jobs` — validate topic, create a conversation/job, and queue the run.
- `GET /conversations/{conversation_id}` — retrieve a conversation and its job/result for the owner.
- `GET /research-jobs/{job_id}` — retrieve job status, stages, warnings, and available result metadata for the owner.
- `POST /research-jobs/{job_id}/evidence-decision` — submit the limited-evidence decision when the job is waiting.
- `GET /research-jobs/{job_id}/paper` — retrieve paper content and citations for the owner.
- `GET /research-jobs/{job_id}/docx` — download the completed DOCX for the owner.

### 11.3 API behavior

- Requests and responses shall have documented JSON schemas.
- Validation errors shall identify the input field and safe corrective action.
- Unauthenticated requests shall receive an authentication error.
- Authenticated requests for another user's resource shall not reveal whether that resource exists.
- Unexpected server errors shall include a request/correlation ID in the response and logs, but no stack trace or secret.
- Job creation shall return a job identifier and initial status without waiting for completion.
- Status retrieval shall be read-only; it shall never restart work.

## 12. Technical architecture requirements

### 12.1 Components

- **React client:** Renders account screens, workspace, topic input, progress, history, result, and DOCX download.
- **FastAPI server:** Handles authentication, validation, authorization, conversation/job APIs, and artifact download authorization.
- **Python worker:** Runs the existing research pipeline outside the request/response path and records stage/job updates.
- **MongoDB:** Stores account, conversation, job, and progress state.
- **Private artifact storage:** Stores generated DOCX output. Local private storage is acceptable during local development; deployed storage must not be directly public.
- **LLM and academic providers:** Called only from the server/worker using server-managed secrets.

### 12.2 Pipeline integration constraints

The current pipeline is a command-line-oriented Python module with console output/input and JSON state persistence. It also binds a current session through shared module state. Therefore:

- The web API must not call the whole synchronous pipeline inline and wait for the browser request to finish.
- Console prompts must be converted into persisted job states and web actions.
- Console output must be converted into structured, user-safe progress events; the UI must not parse raw terminal text as its contract.
- Each run must use its own topic, session, settings, status, and output.
- The current global session binding must not allow concurrent jobs to mix data. Until the pipeline is made concurrency-safe, the MVP worker must process no more than one pipeline job at a time.
- The web path must not use the command-line `last_session.json` pointer to determine a user's latest run.
- Pipeline stages and their outputs must be persisted in a way that allows the web interface to reopen a run after refresh or process restart.
- The worker must distinguish a completed paper marked `draft_needs_review` from a run that failed before producing a paper.

### 12.3 Recommended implementation direction

Use React for the client and FastAPI for the Python web API so the existing pipeline can remain in Python. Use a separate worker process for long jobs. MongoDB is the application database. The exact worker broker, deployment target, and session mechanism remain implementation decisions and should be selected before deployment work.

## 13. Non-functional requirements

### 13.1 Security

- Passwords must use a modern adaptive password-hashing implementation; never use reversible encryption or a fast general-purpose hash for password storage.
- All provider credentials must be loaded server-side from environment/secret configuration and must never be returned to the client.
- All routes returning user data or files must authenticate and enforce owner checks.
- Use HTTPS in any deployed environment.
- Protect session credentials using an appropriate secure browser session mechanism; do not put long-lived secrets in browser local storage.
- Apply reasonable request limits to sign-up, sign-in, and job-creation endpoints.
- Validate all client-supplied IDs and fields on the server.
- Do not log passwords, session tokens, API keys, full sensitive provider payloads, or raw private file contents.
- Configure CORS to allow only the intended web client origins in deployed environments.
- Keep `.env` and secrets out of source control.

### 13.2 Privacy and isolation

- Store only the information needed to provide accounts, history, progress, and paper downloads.
- Do not expose source full text or internal claim evidence unless it is part of the intended paper/report interface.
- Separate user-visible warnings from internal diagnostic logs.
- Ensure error responses do not disclose another user's records.
- Define retention and deletion policy before the app is made available beyond local/semester-project use.

### 13.3 Reliability

- A browser refresh must not lose accepted job state.
- A temporary browser/network disconnect must not duplicate or corrupt the job.
- A worker restart must leave jobs in a detectable state; the system must not display them as completed if they were interrupted.
- Stage transitions and generated results must be persisted before the corresponding success state is shown.
- Search provider rate limits and LLM errors must result in visible warnings or a safe failure state.
- DOCX export failure must not erase an already persisted paper result.

### 13.4 Performance and responsiveness

- Authentication, history, and status endpoints should return promptly and independently of research execution.
- Starting a run must return an accepted/queued response without waiting for the paper generation to finish.
- The interface should receive status updates without requiring page reload.
- **Open decision:** Numeric response-time targets and expected simultaneous user/job counts have not yet been set.

### 13.5 Accessibility and usability

- All forms and controls must be keyboard accessible.
- Errors and job state changes must be understandable without relying on color alone.
- Text and status indicators must remain readable at common desktop and mobile viewport widths.
- The app must distinguish user messages, system updates, warnings, and paper content.
- The user must be able to identify the submitted topic and current run status at a glance.

### 13.6 Maintainability

- Keep frontend, API, worker, and pipeline adapter boundaries explicit.
- Use typed request/response models for the API.
- Keep API secrets and deployment settings out of committed source.
- Record structured logs with job/request correlation IDs.
- Version API schemas and persisted job records where practical so future changes do not silently break saved history.

## 14. Error and edge-case behavior

| Situation | Required behavior |
|---|---|
| Empty or too-short topic | Do not create a job; show the topic rule next to the input |
| Topic exceeds maximum length | Do not silently truncate; show a correction message |
| User is not signed in | Send to sign-in; do not create or reveal research records |
| Duplicate submission | Reuse/return the accepted job response or reject the duplicate safely; do not start two identical jobs from one click/retry |
| No usable sources | Mark the job failed with a plain-language reason and show the last completed stage |
| Limited evidence | Enter `waiting_for_user` and show continue/stop choices |
| Provider rate limit | Show a warning or failed status as appropriate; never claim the provider succeeded when it did not |
| Pipeline exception | Persist a safe failure state and correlation ID; retain diagnostic details only in server logs |
| Paper has unresolved checks | Show the paper as a draft needing review and display its issue summary |
| DOCX generation fails | Keep the paper view available and show download failure separately |
| History API temporarily fails | Keep the page stable and offer retry; do not show a false empty history |
| User opens another user's ID | Return a non-disclosing not-found/authorization response; do not return data |
| User signs out during a run | Keep the run on the server; require sign-in to view it again |
| User refreshes during a run | Reload the same conversation/job and current status; do not resubmit the topic |
| Worker/app restarts during a run | Mark/recover the job according to persisted state; never present stale `running` as a completed result |

## 15. Acceptance criteria for the MVP

The MVP is acceptable when all of the following are true:

1. A new user can create an account with an email and password and then sign in.
2. A signed-out visitor cannot start research, open history, or download a paper.
3. A signed-in user can submit a valid topic and receives a job/conversation identifier promptly.
4. An invalid topic is rejected with a clear message and does not create a job.
5. Research runs outside the initial HTTP request and exposes persisted progress.
6. Refreshing the page during a run restores that same run without starting a duplicate.
7. If the evidence gate needs a decision, the user can continue or stop from the interface and the decision is recorded.
8. A completed run displays its paper content, citations, references, and quality status.
9. A `draft_needs_review` result remains available but is visibly labeled and includes its unresolved issue summary.
10. The user can download the generated DOCX while authenticated.
11. The user's history lists and reopens only that user's runs.
12. A user cannot access another user's conversation, job, paper, or DOCX by changing an identifier.
13. Provider secrets are absent from browser responses, browser storage, and application logs.
14. A failed search, pipeline stage, or DOCX export is shown accurately and does not masquerade as success.
15. The web application can be used without opening a terminal or responding to a terminal prompt.

## 16. Assumptions and dependencies

- The existing research pipeline remains the paper-generation engine for this phase.
- The current pipeline's topic constraints are at least three words, at least ten characters, and at most 300 characters.
- The default research behavior and pipeline settings remain server-controlled.
- Existing references, reports, and DOCX generation functions may be reused through a web adapter after they are made safe for job-based use.
- The application requires access to MongoDB, the configured LLM provider, and the academic search providers used by the pipeline.
- External providers may be rate-limited or unavailable; the UI must treat this as a possible operational condition.
- One worker at a time is the safe MVP assumption while pipeline session state is shared globally.
- The app's initial user base and deployment environment are not yet specified.

## 17. Open decisions

These questions should be answered before the affected feature is implemented:

1. Is email verification required before research can start?
2. Is password reset required in the MVP, or is an administrator-managed reset acceptable for the initial class demo?
3. Where will the app run first: only on the developer's computer, on a class server, or on a public host?
4. Which MongoDB deployment will be used for development and demonstration?
5. Which session approach will be used between React and FastAPI?
6. Which worker/queue mechanism will run pipeline jobs?
7. What are the expected maximum number of users and simultaneous jobs for the semester demo?
8. How long should accounts, conversations, paper data, and DOCX files be retained?
9. Should users be able to delete their own history in the first release?
10. How should an interrupted job be shown after an application/worker restart: failed, queued for automatic restart, or manual restart in a later phase?
11. What numeric response-time and job-start targets should be used?

## 18. Deferred roadmap (not MVP commitments)

The following ideas may be considered after the first release is stable. Listing them here does not authorize their implementation now:

- Add a source by DOI.
- Source selection and replacement controls.
- PDF or URL input.
- Editable research plans and advanced controls.
- In-app paper editing and follow-up requests.
- Password recovery and email verification if omitted from MVP.
- Search, rename, archive, or delete history.
- Multiple research jobs in parallel.
- Collaboration, sharing, and additional export formats.

## 19. Change control

Any addition beyond the included scope should be recorded as a requirement change with its user value, implementation impact, data/security impact, and acceptance criteria. The first release should remain focused on sign-in, topic submission, pipeline progress, cited paper delivery, DOCX download, and saved history.
