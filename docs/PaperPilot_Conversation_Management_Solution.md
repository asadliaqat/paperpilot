# PaperPilot conversation management: corrected diagnosis and solution

## Purpose

This document explains why PaperPilot still loops when asked to revise the abstract and lays out a reliable fix. It is based on the latest screenshot and the code at the current `main` commit. The screenshot is important because it reveals a second bug that the earlier analysis missed.

## What the latest screenshot proves

The user asks: “Please revise the abstract to add more detail while keeping it supported by the paper.” PaperPilot replies: “Which section should use the new evidence?” The user answers “abstract,” then PaperPilot replies: “Which section should I change?”

These are two different clarification responses from the edit pipeline:

1. “Which section should use the new evidence?” comes from the `ADD_MORE` branch in `modules/pipeline.py`.
2. “Which section should I change?” is the generic edit clarification.

The first answer is a strong clue: the request is incorrectly classified as an evidence search. In the current pipeline, `add more detail` matches both the `EXPAND` rule and the later `ADD_MORE` rule. The pattern loop overwrites the earlier intent with the later one. “Add more detail” means expand the writing; “find/add more evidence” means search for sources. Those operations must not share the same trigger.

There is also a production-versus-source discrepancy. In the current repository, the first message identifies `abstract` as a special target. If the clarification is saved and this same version of the worker processes the reply “abstract,” the pending request should resume at the abstract edit path. The second generic question in the screenshot should not be produced by that code path. Therefore, either the running worker is not using this repository version, or it is not loading the same saved session that contains the pending clarification. The screenshot alone cannot distinguish those two deployment/state problems.

## Why the previous fix was incomplete

The earlier changes added an abstract target and a pending clarification field, but left the edit-intent rules ambiguous:

- The pipeline checks a list of regular expressions in order and assigns a new intent every time a pattern matches. It does not stop after the best match.
- `add more detail` matches `EXPAND`, then `add more` also matches `ADD_MORE`; the latter wins.
- The API router and the pipeline interpreter each classify the same message separately. The router currently misses the phrase “add more detail,” while the pipeline recognizes it as both expansion and evidence search.
- The abstract is a special manuscript field, not an item in the section array. Any generic “select a section” path needs to account for that special target.
- A pending clarification is stored in the pipeline session file. The next worker task must reload that exact session file for continuation to work. If the deployed worker loads a different path, container-local state, or an older version, the user’s answer becomes a fresh command and the loop returns.

This is why adding one more phrase to a keyword list is not a complete conversation solution. The app needs one unambiguous interpretation for each turn and explicit state for unfinished requests.

## Desired behavior for this request

For “Please revise the abstract to add more detail while keeping it supported by the paper,” PaperPilot should derive a plan such as:

```json
{
  "operation": "expand_text",
  "target": { "type": "abstract" },
  "instruction": "Add relevant detail while keeping every claim supported by the paper.",
  "constraints": ["use only supported findings", "do not invent facts or numbers"],
  "needs_clarification": false
}
```

It should then revise the abstract, validate the result, save a revision, refresh the visible paper and DOCX, and reply with a short confirmation. No section question is needed because the user named the abstract explicitly.

If the user says “make it more detailed” without identifying what “it” refers to, PaperPilot can ask which part they mean. It must store that exact request as pending. If the user answers “abstract,” it should combine that answer with the original instruction and continue the requested expansion. It must not reinterpret “abstract” as a new, standalone edit.

## Solution design

### 1. Parse the whole request once

Replace overlapping independent regex assignments with one structured intent parser. It should extract separate fields rather than force the request into one broad “role”:

- **Operation:** ask, rewrite, expand, shorten, change tone, add evidence, undo, or start new research.
- **Target:** abstract, a specific section ID, the whole paper, sources, or a referenced prior answer.
- **Requested result:** what the user wants changed or answered, using their wording.
- **Constraints:** evidence-only, keep citations, preserve meaning, length/tone preferences, and other explicit requirements.
- **Clarification state:** whether a required target or decision is truly missing.

Use a validated structured response and reject invalid operation/target combinations. Do not let a later matching rule silently overwrite an earlier decision.

### 2. Make intent precedence explicit

If a lightweight rule layer remains, give it non-overlapping precedence:

1. Explicit control commands: undo, cancel, confirm.
2. Explicit research operations: “find/add more sources,” “search for evidence,” “find recent studies.”
3. Writing changes: “add more detail,” “make more detailed,” “elaborate,” “expand,” “make concise,” “rewrite,” “make natural.”
4. Questions about the paper.
5. Ask the model to interpret only when the request still cannot be classified.

Evidence search should require a source/search target such as sources, studies, papers, or evidence. “Add more detail” by itself must be a writing expansion. Classify once at the API boundary, persist that plan with the queued task, and have the worker execute it rather than classifying the raw text again.

### 3. Treat the abstract as a first-class target

Represent the abstract in the same target model as sections, but keep its special storage and validation rules. Aliases such as “summary” should resolve to the abstract target. Abstract edits should:

- Preserve the user’s specific style and content request.
- Use supported paper claims and the full current manuscript as context.
- Preserve evidence, numeric, citation, and scope constraints.
- Save the previous abstract for Undo.
- Update the rendered paper, report, and downloadable DOCX.
- Return a clear result describing whether the abstract changed.

Regenerating the abstract is different from searching for additional evidence. The system should not launch discovery unless the user asks for sources/studies or otherwise clearly requests research.

### 4. Store a resumable pending request

Persist pending interaction state with the conversation/job record in MongoDB, rather than relying only on a worker’s local filesystem. Store at least:

- The original request and parsed plan.
- The exact missing field, such as `target`.
- The question sent to the user.
- The draft revision number the request was based on.
- A status and expiry/cancel behavior.

On the next user message, resolve it against the missing field first. Merge the answer into the original plan, then execute. Clear the pending record only after completion, explicit cancellation, or safe expiry. This makes continuation survive worker restarts and keeps the API and worker on the same state.

### 5. Use one conversation orchestrator

The frontend action menu (`Ask or edit`, `Ask about paper`, `Revise draft`, and `Add evidence`) should be an optional hint, not a fixed personality or a constraint on natural language. The message meaning, current paper, recent conversation, and pending request should drive the plan. If a user chooses “Revise draft,” that can raise the parser’s confidence in an edit, but the actual target and desired result still come from the user’s words and context.

The orchestrator should own this loop:

```text
new message
  → load conversation, current draft revision, and pending request
  → resolve a reply to a pending question, if one exists
  → parse one structured plan
  → ask one specific clarification only if required
  → execute the matching paper operation
  → validate and persist revision/result
  → return a concise response
```

This separates language understanding from editing tools. The agent can follow varied user phrasing while the tools still enforce evidence and revision safeguards.

### 6. Return useful, professional responses

After an edit, confirm what changed and where. If the edit cannot be completed, state the actual blocker and keep the old draft intact. Do not emit internal operation prompts such as “Which section should use the new evidence?” when the user has already specified an abstract revision.

### 7. Add end-to-end regression cases

Before another production release, cover at least these flows end to end:

| User turn(s) | Expected result |
| --- | --- |
| “Make the abstract more detailed while keeping it supported by the paper.” | Abstract edited; no clarification; no source search. |
| “I don’t like the abstract; make it sound less generic.” | Abstract rewritten to the requested style, grounded in supported findings. |
| “Make it more detailed.” → “Abstract.” | One target clarification, then the original expansion resumes on the abstract. |
| “Add more evidence about the conclusion.” | Source search and evidence integration in the conclusion. |
| “Make the conclusion more detailed.” | Writing expansion only; no source search unless requested. |
| “Make the conclusion clearer.” where multiple headings match | Ask which exact heading; after answer, edit only that section. |
| Undo after abstract/section edit | Restore the prior text, saved paper, and DOCX. |
| Worker restart between clarification and reply | Pending clarification remains available and resumes correctly. |

Assertions should check the parsed operation, target, pending-state transition, actual paper change, and revision/Undo behavior—not just the assistant’s text.

## Production rollout and diagnosis

1. Fix the `EXPAND` / `ADD_MORE` overlap first and make API classification and worker execution share one persisted plan.
2. Add durable pending clarification state and the end-to-end regression cases.
3. Deploy the API and the process running `python -m app.worker` from the same repository commit. Research work and chat edits are executed by the worker; deploying only the frontend or API is insufficient.
4. Log a safe build identifier and parsed plan metadata (`operation`, `target`, `pending_request_id`, and draft revision) for each task. Do not log credentials or full private text unnecessarily.
5. Start a new research conversation and repeat the exact request. Verify the worker log reports `expand_text` with target `abstract`, and that no `ADD_MORE` operation is queued.

For this screenshot, the immediate code-level defect is the intent collision: “add more detail” becomes `ADD_MORE`. The subsequent repeated clarification additionally means the live continuation path is not behaving like the current repository code. The fixed parser and logged build/plan metadata will distinguish a remaining code defect from a worker deployment or session-state mismatch.

## Fix applied in the workspace

The current implementation now stops at the first matching, prioritized edit intent. “Add more detail,” “make more detailed,” and “elaborate” are writing expansion requests; source discovery requires a source/evidence/study target. Expanding an existing section uses its currently supported claims rather than silently searching for unused claims.

The API now routes short replies to a clarification into edit handling. The worker restores and saves pending clarification state on the MongoDB conversation record, so a response such as “Abstract” can continue the earlier request after a worker restart or when the session file is not the only durable state. The existing session-file state remains available for compatibility.

Python syntax compilation and whitespace checks passed after these changes. Automated chat regression tests have not been run.
