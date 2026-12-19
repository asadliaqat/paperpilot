# PaperPilot chat follow-up bug analysis

## Executive diagnosis

The screenshot shows a chat edit-routing bug. PaperPilot receives each message and returns a normal application response, but the edit interpreter repeatedly falls into its generic “Which section should I change?” clarification. This is not evidence of a sign-in, MongoDB, Railway, or research-generation failure: a paper exists, and the conversation messages are being processed by the conversation worker.

The specific request, “I do not like the abstract. It looks so AI generated,” should be treated as a request to revise the abstract. Instead, the current pipeline only edits entries in `paper.sections`; the abstract is stored separately in `paper.abstract`. When the next user message is only “Abstract,” it still cannot resolve that target through section matching. A reply of “Conclusion” can also fail because heading matching is exact and has no robust aliases or normalization.

## What happens to a follow-up message

1. The frontend sends the typed text and selected action to the conversation endpoint. After a successful send, it resets the selected action to `auto` (`webapp/frontend/src/App.jsx`, `sendMessage`).
2. The API classifies the action and stores the message plus a queued conversation task (`webapp/backend/app/main.py`, `post_conversation_message`). The classifier recognizes a narrow set of edit phrases; “I do not like the abstract” is not one of its explicit edit patterns (`webapp/backend/app/conversation_tasks.py`, `classify_followup`).
3. The worker loads the research session. Only `question` gets a separate question-answering path; other actions go through `pipeline.edit` (`webapp/backend/app/worker.py`, `process_conversation_action`).
4. `pipeline.edit` calls `interpret_edit`, which tries to infer the intent and find target section IDs. If it cannot identify a section, it returns the generic clarification (`modules/pipeline.py`, `interpret_edit`).
5. The next message is processed as a new edit command. The session does contain chat history in model context, but there is no durable structured “waiting for section choice” state that binds the reply “Abstract” to the original revision request (`modules/pipeline.py`, `append_message`, `build_context`, `edit`).

## Root causes

### 1. The abstract is not an editable section

The manuscript’s abstract is stored as `paper["abstract"]`; normal sections are in `paper["sections"]` (`modules/pipeline.py`, assembly stage and `render_markdown`). The edit target resolver only scans `paper.sections`. Consequently, replying “Abstract” can never yield a section ID. The normal edit executor also loops over section records and has no dedicated abstract-revision operation. This is the clearest reason the conversation in the screenshot loops.

### 2. Clarification does not resume the original request

The pipeline records messages in `chat_history`, and passes recent context to the model, but it does not persist a structured pending clarification with fields such as original instruction, unresolved target, and expected reply. A short reply such as “Abstract” is therefore handled as a fresh edit. The only explicit pending interaction is `pending_edit` for confirmation flows (for example, typing “yes” after a consequential source removal), not general edit clarification.

### 3. Section matching is brittle

The interpreter accepts the model’s target only when a returned heading exactly matches a stored heading, then tries a simple heading-substring check against the original message. There is no canonicalization for punctuation, pluralization, aliases, or common shorthand. “Conclusion” will not necessarily match headings such as “Conclusions” or “Conclusion and recommendations.” If no match is found, the user sees the same generic prompt even when their intent is understandable.

### 4. Natural-language edit intent is under-detected

The API’s deterministic classifier recognizes specific verbs such as “shorten,” “rewrite,” “rephrase,” and “change the tone.” It does not explicitly recognize dissatisfaction or style requests such as “I don’t like this,” “sounds AI-generated,” “make this sound natural,” or “make the abstract less generic.” Such text reaches the pipeline as `auto`, where it depends on a model interpretation and then the fragile target resolver.

### 5. The chosen “Revise draft” action does not force an edit operation

The frontend offers a `Revise draft` action, and the API accepts it as `edit`. The worker’s behavior for `edit` is still to pass the raw message to `pipeline.edit`; the action does not provide a target or force a revision. Choosing that menu option therefore cannot resolve the abstract/heading problem on its own.

### 6. Abstract refresh is missing after ordinary section edits

There is a helper, `_refresh_paper_abstract`, and special edit paths call it, including evidence changes. The regular section-edit path does not. Even after section targeting is fixed, revising a body section can leave the displayed abstract inconsistent with the paper. Abstract revision itself also needs versioning and undo support so that the edit history stays coherent.

## Secondary limitation: paper Q&A context

The worker’s separate `question` path supplies the model with the abstract, references, and a capped list of supported evidence statements. It does not include the full paper text or the prior conversation. Therefore, questions that require the full argument, section context, or conversational continuity may receive incomplete answers. This is distinct from the screenshot’s edit clarification loop, but it can also make chat feel like it is not following the user’s requirements.

## Why the screenshot looks this way

The visible sequence is consistent with this control flow:

| User message | Intended behavior | Current behavior consistent with the code |
| --- | --- | --- |
| “I do not like the abstract. It looks so AI generated” | Recognize style dissatisfaction and target the abstract | Falls through to edit interpretation; the abstract is not among section targets |
| “Abstract” | Resolve the unanswered target and continue the pending revision | Treated as a fresh message; still cannot resolve to a section ID |
| “Conclusion” | Apply the same pending revision to the conclusion | May fail exact heading matching; again produces the generic clarification |

The screenshot alone cannot reveal the live paper’s exact section headings or the model’s hidden JSON response, so the “Conclusion” row is a likely additional failure mode rather than a certainty. The abstract mismatch and lack of pending clarification state are directly established by the code structure.

## What is working

- The frontend submits the messages.
- The API accepts them and creates conversation action jobs.
- The worker processes those jobs and stores assistant replies.
- The paper is already generated and available to the conversation.

The repeated clarification is generated by the application’s edit logic; it is not a transport-level failure. If the worker itself failed, the API stores a different generic failure reply (“I couldn’t complete that request...”), which is not the response shown in the screenshot.

## Recommended fix order

1. **Add a real abstract target.** Resolve abstract aliases (`abstract`, `summary`) to an explicit special target, implement its edit path, validate against supported claims and scope, save a prior abstract version, refresh the rendered paper and DOCX, and support undo.
2. **Make clarifications resumable.** Persist a pending clarification object containing the original instruction, action type, candidate targets, and prompt. Interpret the next reply as an answer to that prompt; clear or update the object on completion/cancel. Do not use open-ended model history as the only continuation mechanism.
3. **Normalize and resolve section names.** Normalize case, punctuation, whitespace, singular/plural, and known aliases; prefer exact canonical matches, then safe fuzzy candidates. If two candidates remain, ask a specific disambiguation such as “Do you mean Conclusion or Conclusion and recommendations?”
4. **Route edit language explicitly.** Expand intent handling for “I don’t like,” “sounds AI-generated,” “make it natural,” “polish,” and similar requests. Preserve user wording as the revision instruction instead of replacing it with a generic one.
5. **Honor action selection.** `edit` should enter edit handling predictably, and the selected action should either stay active until changed or be clearly shown to reset. The message text still needs a resolvable target or a focused clarification.
6. **Keep the abstract synchronized.** After a successful body-section edit, regenerate or explicitly review the abstract, save it in the same revision record, and make undo restore both the section and abstract.
7. **Improve paper Q&A context.** Supply the relevant complete sections and references, with a bounded conversation history, to the question-answering route. Keep the evidence-only rule and citation validation.
8. **Add regression coverage before deployment.** Cover the exact screenshot dialogue, abstract revision, conclusion aliases, ambiguous-heading clarification and continuation, abstract refresh after a section edit, undo, and paper-Q&A follow-ups. Assert both the assistant response and the saved paper revision.

## Acceptance example

For “I do not like the abstract. It looks so AI generated,” the system should resolve the target to the abstract and preserve the style request. It should either revise the abstract immediately using only supported content or ask one focused question about the desired tone. If it asks a question, the pending request must be saved; a reply like “make it more natural and concise” should continue that same abstract edit rather than start a new unscoped edit. The resulting revision should be visible in the paper and DOCX, and Undo should restore the previous abstract.

## Files to inspect for implementation

- `webapp/frontend/src/App.jsx` — follow-up action selection and send behavior.
- `webapp/backend/app/conversation_tasks.py` — automatic follow-up intent classification.
- `webapp/backend/app/main.py` — conversation message and queued-task creation.
- `webapp/backend/app/worker.py` — dispatch to question answering or draft editing.
- `modules/pipeline.py` — edit interpretation, section target resolution, clarification, revisions, abstract generation, and undo.

## Implementation status

The fixes described above have now been applied in `modules/pipeline.py`, `webapp/backend/app/conversation_tasks.py`, and `webapp/backend/app/worker.py`. Python syntax compilation and `git diff --check` completed successfully. Automated chat regression tests were not added or run in this implementation pass.
