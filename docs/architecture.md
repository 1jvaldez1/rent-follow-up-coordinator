# Architecture: planned vs. built

The architecture is the one designed in Assignment 2: nine elements around one store,
following the course's Case and Workflow Intelligence pipeline, with a narrow Document
Intelligence step for leases. No processing element calls another; each reads from and
writes to the store (E4). Only E1 and E6 call the GenAI service.

## Elements

| Element | Responsibility | Code | Status |
|---|---|---|---|
| E1 Lease Intake | Registers leases, proposes the six rent terms | `src/rent_coordinator/lease_extraction.py` (GenAI, prompt `lease-v1`); `rent_roll.py` loads the reviewed rent roll for the demo data | Built (B6, CH-38): every term a Candidate with its quote; arithmetic in code; cover lines never sent to the model |
| E2 Payment Intake | Matches Zelle rows by registered sender name; skips repeats | `src/rent_coordinator/payment_intake.py` | Built (B3); upload from the workbench (`import_zelle_text`, `workbench.upload_payments`, CH-36) |
| E3 Message Intake | Attaches texts and call notes to a tenant; skips repeats | `src/rent_coordinator/message_intake.py` | Built (B4) |
| E4 Case Record and State Store | Holds every record, its status and source link; enforces write rules | `src/rent_coordinator/store.py` (`Store`) | Built (B2) |
| E5 Case Engine | Applies rules R1 to R9: cases, allocation, promise checks, flags, draft withdrawal | `src/rent_coordinator/case_engine.py` | Built: R1 to R7 (B3), R7 conflicts and R8 (B8); R9 belongs to E7 (B5) |
| E6 Extraction and Drafting Service | Proposes candidates from a thread; fills drafts from approved templates | `src/rent_coordinator/extraction.py` (E6 extraction), `extraction_prompt.py` (versioned prompt), `llm.py` (the one GenAI adapter); `drafting.py` and `message_templates.py` (drafting, no GenAI) | Extraction built and evaluated (B7, V-17d). Drafting built (B8, V-20) |
| E7 Task and Queue Service | Builds the daily list and manual queues; changes no record | `src/rent_coordinator/queues.py` | Built (B5) |
| E8 Review Workbench | Shows items beside sources; records reviews, approvals, decisions | `src/rent_coordinator/workbench.py` (actions, role checks); `app/workbench_app.py` (Streamlit screen) | Built (B5); owner view `owner_view.py` and `app/owner_app.py` (CH-33, plain sentences CH-34); demo shortcut `demo.enter_labeled_candidates` (CH-35); owner decides on his page (`decide_on_flag`, CH-37) |
| E9 Outcome and Audit Record | Append-only history of accepted and refused writes | `src/rent_coordinator/store.py` (`audit_events` table) | Built (B2) |

Module names for unbuilt elements are planned and may change; this table is updated when they land.

## Record types

From Assignment 2, Section 7.3, as implemented in `store.RECORD_TYPES`.

| Record | Statuses | Written by |
|---|---|---|
| lease | Current, Ended | E1; owner marks Ended in E8 |
| rent_term | Candidate, Confirmed, Corrected, Rejected | E1 proposes; E8 reviews |
| payment | Matched, Unmatched, Reversed | E2; E8 matches by hand |
| message | Attached, Unmatched, Extracted | E3; E6 marks Extracted; E8 matches by hand |
| case | Due, Late, Partial, Promised, Promise broken, Escalated, Closed | E5 only |
| candidate | Candidate, Confirmed, Corrected, Rejected, Superseded | E6 proposes; E8 reviews; E5 supersedes |
| draft | Draft, Approved, Sent, Withdrawn | E6 fills; E5 withdraws; owner approves and marks Sent |
| flag | Open, Resolved | E5 raises; owner resolves |
| decision | Recorded | Owner, in E8 |
| queue_item | Open, Done | Intake elements and E5 add; E8 closes (added, see CH-03) |
| audit event | Accepted, Refused | E4 on every write attempt (stored in `audit_events`) |

## Controls: where each is enforced

| Control | Rule | Enforced in | Tested by | Status |
|---|---|---|---|---|
| C1 | Only E5 writes a case (balance, allocations, state) | `Store._check` | `test_c1_*` | Built |
| C2 | E1 and E6 write Candidate and Draft status only | `Store._check`, `GENAI_ALLOWED` | `test_c2_*` | Built |
| C3 | Confirmed, Corrected, Rejected only from E8 with a user; prior value kept | `Store._check`, `record_versions` table | `test_c3_*` | Built |
| C4 | Owner-only: approve or send a draft, record a decision, resolve a flag, end a lease | `Store._check`, `OWNER_ONLY`, and `workbench._owner_only` before every owner action | `test_c4_*`, `test_nfr05_*`, screen smoke test | Built (two layers) |
| C5 | No interface to a tenant; owner sends from his phone and marks Sent | Boundary: no send function exists; `mark_sent` only records it | Code review; `test_owner_edit_of_draft_is_recorded` | Built |
| C6 | Term, candidate, flag, allocation, payment, message need a source link | `_source_missing` | `test_c6_*` | Built |
| C7 | GenAI reachable only from E1 and E6; format check; model and prompt versions recorded | `llm.py` imported only by `extraction.py`; `extraction.check_reply` refuses a malformed reply whole; every candidate carries provider, model and prompt version | `test_only_e6_reaches_the_genai_service`, `test_reply_out_of_form_*`, `test_candidates_are_candidate_status_*` | Built |
| C8 | Extraction switched on per language only after the labeled test set meets its threshold | `extraction.Gate` reads `eval/gate.json`, written by `scripts/evaluate_extraction.py` per model and prompt version (CH-24) | `test_without_an_evaluation_nothing_is_sent`, `test_gate_switches_on_one_language_only`, `test_changed_prompt_or_model_*` | Built; on for both languages for Haiku and Sonnet on `extract-v2` (V-17d) |
| C9 | Drafts filled only from owner-approved templates; no legal wording | `drafting.fill` uses only `message_templates.TEMPLATES` (versioned); owner edits recorded by `approve_draft` | `test_c9_*`, `test_nfr11_*`, `test_nfr12_*`, `test_owner_edit_of_draft_is_recorded` | Built; owner approval of the wording at B9 |
| C10 | Every accepted and refused write is appended to an audit log with no update or delete | `audit_events` + SQLite triggers | `test_every_accepted_write_*`, `test_audit_log_is_append_only` | Built |
| C11 | Synthetic data only; tenants identified by ID; E3 accepts company-phone exports only | `scripts/generate_data.py`, `DATA_INVENTORY.md`, `import_messages` | `test_every_file_is_in_the_inventory`, `test_c11_*` | Built |

## Processing rules: where each is implemented

| Rule | Name | Implemented in | Tested by | Status |
|---|---|---|---|---|
| R1 | Case opening | `CaseEngine._periods`, `confirmed_terms` | `test_r1_*`, answer-key test | Built |
| R2 | Allocation | `CaseEngine._allocate` | `test_r2_*`, `test_fr03_excess_goes_to_manual_queue` | Built |
| R3 | Reversal | `import_zelle` marks Reversed; `_payments` excludes it | `test_r3_*`, answer-key test | Built |
| R4 | Promise activation | `_promises`, `_supersede_promises` | `test_r4_*` | Built |
| R5 | Promise check | `CaseEngine._state` | `test_fr10_*`, `test_r5_*` | Built |
| R6 | Unclear promise | `_unclear_promise_actions` | `test_r6_*` | Built |
| R7 | Escalation | `CaseEngine._escalate`: one flag per broken promise or plan (limit 1, owner setting), 30 days past the late date, ended lease with balance, sensitive mention, open conflict (`_conflicts`, CH-29; flagged even on an escalated case); plain-words messages; each flag keeps its figures (`facts`) for the owner view's sentence (CH-34) | `test_r7_*`, `test_broken_payment_plan_*`, `test_fr13_*`, `test_fr14_*` | Built |
| R8 | Draft withdrawal | `CaseEngine._withdraw_drafts` on every run, including a draft the case no longer needs (`drafting.needed_draft`, CH-32); `workbench.approve_draft` checks again (`drafting.stale_reason`, CH-31) | `test_r8_*`, `test_open_conflict_blocks_drafts_*` | Built |
| R9 | Stale import | `queues.import_status` | `test_r9_*` | Built |
| R10 | Repeat import | `import_zelle`, `enter_cash`, `import_messages`, `add_call_notes` | `test_fr17_*` | Built |
| Fees | Late fees (owner schedule, CH-20) | `CaseEngine._late_fees` | `test_late_fees_follow_the_owner_schedule` | Built: shown, never added to the balance |

## GenAI access (B7)

One adapter, `llm.py`, with one call: `complete_json(system, user, schema)`. The provider is a
setting in `.env` (CH-07): `anthropic` (Claude API, default; model in `ANTHROPIC_MODEL`),
`ollama` (local model) or `recorded` (replays a saved evaluation run, no network). Any failure to
get an answer raises `LLMUnavailable`, which E6 treats as an outage (NFR-16).

How one thread is extracted:

1. E6 picks cases with tenant texts still in Attached status, one thread at a time.
2. The gate (C8) is checked for the tenant's language and the current model and prompt version.
   Off: the thread waits in the `texts_to_review` queue.
3. The thread is sent with the day and weekday of each message and the rent. No name, phone
   number or tenant ID is sent (NFR-01).
4. The model answers in structured-output mode (a JSON schema), so the reply is one JSON object. It says how
   a date or amount was said; E6 computes the actual date and amount (CH-22).
5. The format check (C7) refuses the whole reply if any item is out of form (CH-23).
6. Each item is written as a Candidate (C2), linked to its messages (C6), with provider, model,
   prompt version and the words it came from. The messages are marked Extracted.
7. Nothing changes a case until a person confirms or corrects the candidate in E8.
