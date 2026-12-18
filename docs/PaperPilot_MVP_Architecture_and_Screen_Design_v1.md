# PaperPilot MVP Screen Design and Architecture

**Document status:** Planning draft  
**Version:** 0.1  
**Date:** 18 November 2026  
**Related requirements:** [PaperPilot Web App MVP Requirements](PaperPilot_Web_App_MVP_Requirements_v1.md)

## 1. Purpose

This document is the next planning step after the MVP requirements. It turns the agreed, limited user flow into screen descriptions and a first system design. It is intended to guide a later wireframe and implementation plan. It does not authorize additional product functionality.

The proposed design keeps the familiar chat layout requested for PaperPilot, while limiting what the chat can do to starting and viewing a research-paper job.

## 2. MVP scope held constant

The screens and architecture in this document include only:

- Email-and-password sign-up, sign-in, and sign-out.
- A chat-style workspace and a basic list of prior research runs.
- Submission of a research topic.
- Automatic execution of the existing pipeline.
- Progress, warnings, and the limited-evidence decision required by the current pipeline.
- A cited paper, references, automated-check status, and DOCX download.
- Reopening saved results belonging to the signed-in user.

Research-plan approval, user-provided sources, PDF upload, paper editing, general follow-up chat, sharing, and advanced research settings remain outside the MVP.

## 3. Screen map

```mermaid
flowchart LR
    A[Sign up] --> C[Research workspace]
    B[Sign in] --> C
    C --> D[New research conversation]
    D --> E[Research running]
    E -->|Limited evidence decision| F[Continue or stop]
    F --> E
    E --> G[Paper result]
    C --> H[Open saved conversation]
    H --> E
    H --> G
```

## 4. Screen designs

### 4.1 Sign-up

```text
+---------------------------------------------------------+
|                         PaperPilot                      |
|                                                         |
|                    Create your account                 |
|                                                         |
|  Email       [____________________________________]     |
|  Password    [____________________________________]     |
|  Confirm     [____________________________________]     |
|                                                         |
|                 [ Create account ]                     |
|                                                         |
|                 Already registered? Sign in            |
+---------------------------------------------------------+
```

Behavior:

- Validate fields before submission and repeat validation on the server.
- Show per-field error text; do not clear valid fields after a correctable error.
- Disable the submit button while a request is in progress.
- On successful account creation, establish the authenticated session and open the workspace.
- If email verification is later required, this screen's success transition will need a verification step; this remains an open decision.

### 4.2 Sign-in

```text
+---------------------------------------------------------+
|                         PaperPilot                      |
|                                                         |
|                         Sign in                         |
|                                                         |
|  Email       [____________________________________]     |
|  Password    [____________________________________]     |
|                                                         |
|                    [ Sign in ]                         |
|                                                         |
|                 New to PaperPilot? Sign up              |
+---------------------------------------------------------+
```

Behavior:

- Use one generic incorrect-credentials message.
- Do not reveal whether the email is registered.
- On success, open the workspace and load the user's history.
- If an authenticated session already exists, route directly to the workspace.

### 4.3 Research workspace: no conversation selected

```text
+----------------------+----------------------------------+
| PaperPilot           |                                  |
|                      |       What would you like to     |
| [ + New research ]   |       research today?            |
|                      |                                  |
| Recent research      |       [ Enter a topic... ]       |
|  Topic A     status  |                    [ Start ]     |
|  Topic B     status  |                                  |
|  Topic C     status  |                                  |
|                      |                                  |
| Account / Sign out   |                                  |
+----------------------+----------------------------------+
```

Behavior:

- The left sidebar contains PaperPilot identity, **New research**, recent history, and account/sign-out access.
- Recent history is loaded only for the authenticated user and sorted newest first.
- The main area shows the empty state and topic input.
- Selecting **New research** opens a clean topic-entry state.
- The topic form shows the three-word, ten-character minimum and 300-character maximum.
- No plan, source, citation-style, date-range, or other advanced controls appear.
- If history is empty, show an unobtrusive message explaining that completed or active runs will appear there.

### 4.4 Research conversation: accepted topic and running job

```text
+----------------------+----------------------------------+
| PaperPilot           | Topic: diabetic retinopathy AI   |
|                      |                                  |
| [ + New research ]   | You                              |
|                      | machine learning for diabetic    |
| Recent research      | retinopathy screening            |
|  Topic A  Running    |                                  |
|  Topic B  Draft      | PaperPilot                       |
|                      | Researching your topic...        |
|                      |                                  |
|                      | Search             Complete      |
|                      | Relevance          Complete      |
|                      | Source selection   Complete      |
|                      | Evidence extraction Running       |
|                      | Claims             Waiting       |
|                      | ...                              |
|                      |                                  |
|                      | [Research is running]            |
| Account / Sign out   |                                  |
+----------------------+----------------------------------+
```

Behavior:

- Show the submitted topic as the user's message.
- Show a single assistant progress card with current stage, completed stages, and the latest safe status message.
- The topic is not resubmitted on refresh. The conversation route identifies the existing job.
- The topic composer is hidden or disabled during the run because follow-up chat is out of scope.
- If the job is reopened from history, load its current state rather than showing a new empty progress indicator.
- Progress stages are presented in pipeline order; the interface does not invent percentages unless the backend supplies a reliable percentage.

### 4.5 Limited-evidence decision

```text
PaperPilot

The research found limited evidence to continue. Some selected
sources did not meet the expected evidence threshold.

[ Continue with limited evidence ]   [ Stop this run ]
```

Behavior:

- This card appears only when the evidence gate explicitly requests a decision.
- Explain the limitation briefly and show available counts/reasons from the backend.
- Disable both actions while the decision is being saved.
- After **Continue**, resume the same job and update its status.
- After **Stop**, show that the run stopped before a complete paper was produced.
- Do not use this card for generic pipeline errors.

### 4.6 Completed paper

```text
+----------------------+----------------------------------+
| PaperPilot           | Topic: diabetic retinopathy AI   |
|                      |                                  |
| Recent research      | Draft — needs review             |
|  Topic A  Draft      |                                  |
|  Topic B  Complete  | [ Download DOCX ]                |
|                      |                                  |
|                      | Paper title                      |
|                      | Abstract                         |
|                      | 1. Introduction                  |
|                      | Body text ... [1]                |
|                      | 2. Methods                       |
|                      | Body text ... [2]                |
|                      | ...                              |
|                      | References                      |
|                      | [1] Source details and link      |
|                      | [2] Source details and link      |
+----------------------+----------------------------------+
```

Behavior:

- Keep the result in the same conversation view so the user can recognize the path from topic to paper.
- Display a quality status above the paper. A draft with unresolved checks must not look identical to a result that passed configured checks.
- Present any unresolved issue summary near the status. Do not expose raw internal exceptions.
- Render title, abstract, keywords, headings, body, in-text markers, and references in a readable hierarchy.
- Clicking an in-text marker should move focus to its reference entry if implemented by the selected UI component.
- **Download DOCX** requests an authenticated file from the API. The browser receives a file download, not a public storage URL.
- If no completed paper exists, do not show the download button.

### 4.7 History item states

Each history row contains the topic or title, last-updated time, and one status label: queued, running, waiting for you, completed, draft needs review, stopped, or failed. Selecting the row opens its existing conversation. The MVP does not provide rename, delete, archive, or search controls.

## 5. Interaction and navigation rules

- A signed-in user lands in the workspace. If a route points to a specific conversation, the app loads that conversation after confirming ownership through the API.
- **New research** clears the active conversation view but does not delete or alter prior jobs.
- Starting research creates exactly one job. UI retries must use an idempotency token or equivalent server-side duplicate protection.
- Browser back/forward navigation should switch between workspace/history and a selected conversation without resubmitting the topic.
- Refreshing any page restores authentication state and then reloads the permitted conversation/job data.
- Sign-out clears authenticated UI state and navigates to sign-in. A job already accepted remains on the server.
- Empty, loading, waiting, warning, failed, and completed states must be visually distinct.

## 6. Proposed system architecture

### 6.1 Component diagram

```mermaid
flowchart LR
    U[Browser: React] -->|HTTPS JSON API| A[FastAPI]
    A --> D[(MongoDB)]
    A -->|enqueue / read status| D
    W[Single Python worker] -->|claim job / update stage| D
    W --> P[Pipeline adapter]
    P --> R[Existing research pipeline]
    R --> X[Academic search and LLM providers]
    W --> F[Private DOCX storage]
    A -->|authorized download| F
```

For the first local/semester-project implementation, MongoDB can hold queued job records and act as the simple job handoff. One worker polls and atomically claims a queued record. This avoids introducing a separate queue service in the MVP. If deployment or concurrency needs grow, the queue can be replaced with Redis/Celery without changing the user-facing job contract.

### 6.2 Request and job lifecycle

1. React sends the topic and an idempotency key to FastAPI.
2. FastAPI authenticates the user and validates the topic.
3. FastAPI creates a conversation and a queued job in MongoDB with the owner ID.
4. FastAPI returns the conversation ID and job ID immediately.
5. The worker claims the job, records `running`, and processes stages serially.
6. The worker persists stage transitions, safe progress messages, warnings, and evidence-gate state to MongoDB.
7. React requests the job status on a short polling interval. **Proposed default:** every 3 seconds while active; stop polling when the job is terminal or the user leaves the conversation.
8. If the job enters the limited-evidence gate, the UI submits the user's choice to FastAPI; FastAPI verifies ownership and stores the decision.
9. The worker continues or stops according to that decision.
10. When a paper is assembled, the worker persists paper data, quality status, and report summary; generates the DOCX into private storage; then records the final status.
11. React displays the persisted result. A download request is authorized by FastAPI before the DOCX is streamed.

### 6.3 Proposed component responsibilities

#### React client

- Render sign-up, sign-in, workspace, conversation, progress, result, and history views.
- Send validated user input to FastAPI; server validation remains authoritative.
- Keep authentication state in a browser-safe mechanism selected during implementation.
- Poll active job status and render persisted state.
- Never call the LLM or academic search providers directly.
- Never contain provider API keys or database connection strings.

#### FastAPI application

- Validate request bodies and authenticated sessions.
- Enforce record ownership before returning a conversation, job, result, or document.
- Create conversations/jobs and make them available to the worker.
- Provide status and result APIs.
- Accept the limited-evidence choice only for a job in the correct waiting state.
- Stream authorized DOCX output.
- Return safe errors with correlation IDs.

#### Python worker

- Claim and execute one job at a time for the MVP.
- Invoke the pipeline adapter with the job's topic and server-side settings.
- Persist stages and outputs as work progresses.
- Convert exceptions into safe job status and internal structured logs.
- Avoid reading or writing a global `last_session.json` pointer for web jobs.

#### MongoDB

Suggested logical collections:

- `users`: normalized email and password hash metadata.
- `sessions`: server-managed login sessions, if opaque cookie sessions are selected.
- `conversations`: owner, title/topic, timestamps, associated job ID, and lightweight message/status data.
- `research_jobs`: owner, topic, status, stage states, warnings, evidence decision, result, and artifact metadata.

The first implementation may embed the small one-run conversation messages in a conversation record. Avoid storing duplicate full result documents in both conversation and job records. Add indexes for unique normalized email, owner plus updated time for history, job status for worker polling, and unique job/conversation IDs.

#### Private artifact storage

- Store DOCX files outside the React static build directory.
- Name artifacts using non-sensitive identifiers; do not use the raw user email or topic as a filesystem path.
- Keep a storage reference and content metadata in the job record.
- Stream through an ownership-checked API route; do not return permanent public URLs.

## 7. Pipeline adapter requirements

The existing pipeline is a command-line flow, so the worker must not simply call its interactive entry point unchanged. The adapter must:

1. Create and bind a session for the specific job.
2. Redirect stage progress into structured job updates instead of relying on terminal output as the UI contract.
3. Replace the `input()` call at the limited-evidence gate with a persisted `waiting_for_user` state and an explicit API decision.
4. Continue from the evidence gate after user approval without rerunning completed search/extraction stages unnecessarily.
5. Preserve source, claim, validation, paper, citation, quality, and report information needed for the final result.
6. Call the DOCX export function and handle its failure separately from paper generation.
7. Map pipeline exceptions and warnings to the job status model without masking source or evidence problems.
8. Ensure one run's session and results cannot be read by another user/job.

The current pipeline uses shared module-level session binding. Until that is refactored into per-run state, only one worker execution may call it at a time. This is a correctness requirement, not a performance target.

## 8. Proposed status transitions

```text
queued -> running -> completed
                  -> draft_needs_review
                  -> failed
                  -> waiting_for_user -> running
                                      -> stopped
```

Rules:

- Only the worker changes a job to `running`, `completed`, `draft_needs_review`, or `failed`.
- FastAPI changes `waiting_for_user` to an accepted decision state only after verifying the job belongs to the caller.
- The worker consumes the decision and resumes or marks the job stopped.
- A worker restart must not leave an indefinitely stale `running` job. The MVP default is to mark a job interrupted/failed after startup reconciliation; automatic stage resume is a later feature unless implementation proves safe.
- The job status is distinct from per-stage state and paper quality status.

## 9. First API contract sketch

These paths are proposed to help screen and component design; exact route names may change.

| Method and path | Purpose | Authentication |
|---|---|---|
| `POST /api/auth/signup` | Create account | Public |
| `POST /api/auth/login` | Sign in | Public |
| `POST /api/auth/logout` | Sign out | Required |
| `GET /api/auth/me` | Restore signed-in state | Required |
| `GET /api/conversations` | List own recent research | Required |
| `POST /api/research-jobs` | Create conversation and queue topic | Required |
| `GET /api/conversations/{id}` | Reopen own conversation | Required |
| `GET /api/research-jobs/{id}` | Read own status/progress/result summary | Required |
| `POST /api/research-jobs/{id}/evidence-decision` | Continue or stop at evidence gate | Required |
| `GET /api/research-jobs/{id}/paper` | Read own paper data | Required |
| `GET /api/research-jobs/{id}/docx` | Download own DOCX | Required |

The job-creation response should include `conversation_id`, `job_id`, and `status`. The status response should include `status`, `current_stage`, `stages`, `warnings`, `updated_at`, and result metadata when available. Provider keys, local paths, full stack traces, and internal cache data must never appear in these schemas.

## 10. Proposed build sequence

This sequence keeps the UI demonstrable before the long pipeline is connected:

1. **Confirm the small set of architecture decisions** listed below.
2. **Create static React screens** for sign-in, sign-up, empty workspace, running job, limited-evidence decision, result, and history using sample data.
3. **Build account and ownership APIs** in FastAPI; connect MongoDB and the chosen session method.
4. **Build conversation/job persistence and status APIs** with a simulated worker job before running the real LLM pipeline.
5. **Build the single-worker queue and recovery status behavior.**
6. **Add the pipeline adapter** to translate stages and evidence-gate behavior into persisted jobs.
7. **Add authenticated result and DOCX download.**
8. **Review error states, data ownership, and the end-to-end journey** before preparing deployment.

## 11. Decisions needed before implementation

The following defaults are recommended for a semester-project MVP. They remain proposals until accepted:

| Decision | Recommended MVP default | Reason |
|---|---|---|
| Initial hosting | Local development, then one class/demo host | Keeps deployment work limited until the flow works |
| Worker throughput | One worker, one job at a time | Prevents shared pipeline session state from mixing jobs |
| Job handoff | MongoDB queued-job record and atomic claim | Avoids adding Redis solely for the first demo |
| Progress updates | Poll job status every 3 seconds while active | Simple to implement and sufficient for one active run |
| Authentication session | Server-managed opaque session in an HTTP-only cookie | Keeps session credentials out of ordinary browser storage |
| Interrupted run | Mark interrupted as failed; do not resume automatically | Avoids accidentally repeating paid/provider calls or using inconsistent partial state |
| Email delivery | Do not require verification for a local-only demo | Avoids an email provider dependency; revisit before public access |
| Password recovery | Defer for a controlled demo; include before open public signup | Reduces first-phase integrations while acknowledging account recovery need |
| Data retention | Retain demo records until the developer resets the local database | Simple for a controlled demo; define deletion/retention before public release |

If the app will be publicly hosted or used by people outside a controlled class demo, review the email, recovery, deletion, and session defaults before deployment.

## 12. Definition of ready for implementation

The MVP is ready to move from planning to implementation when:

- The owner accepts or changes the proposed defaults in Section 11.
- The React screen flow in Sections 3–5 is accepted.
- The API and worker responsibilities in Sections 6–9 are accepted.
- The local/deployment environment and MongoDB target are known.
- No additional features have been added beyond the agreed MVP without a documented scope change.

