# AI assistance log

The Final Project brief asks for a record of material AI assistance, validation work,
rejected or revised outputs, and known limitations. Each build step gets an entry.
AI output is a candidate until it is reviewed and its tests pass.

Tool: Claude (Anthropic), used as a coding assistant in a project holding the course
materials and the Assignment 1 and 2 reports. No real tenant data was given to the AI.

---

## 2026-12-02: Scope and plan

- **AI contribution:** Compared the Assignment 2 build plan (B1 to B9) against the deadline,
  proposed a build order, a Friday-noon checkpoint and a task tracker.
- **Decisions made by me:** Kept the full plan instead of the reduced scope the AI first proposed;
  moved B7 (promise extraction) ahead of B6 (lease extraction); chose a hosted LLM behind an
  adapter, with Ollama as a configuration switch.

## 2026-12-02: B1 synthetic data generator

- **AI contribution:** Wrote `scripts/generate_data.py` and `tests/test_data.py`.
- **Defects found and fixed before commit:**
  - Lease end dates were computed so that some "current" leases ended before November.
    Fixed by drawing start dates from Dec 2025 to Oct 2026 with one-year terms.
  - Leases due on the 1st had payments dated Oct 29 to 31, before the November period opens.
    Under rule R2 those would go to the manual queue, contradicting the answer key (Closed).
    Fixed by keeping every test-month payment inside November.
- **Validation:** data tests pass; generator output is deterministic (seed 4010).
- **Still required from me:** hand check of `answer_key_cases.csv` and `answer_key_payments.csv`
  (recorded in `data/synthetic/DATA_INVENTORY.md`).

## 2026-12-02: B2 store, write rules and audit log

- **AI contribution:** Wrote `src/rent_coordinator/store.py` and `tests/test_store.py` from the
  Assignment 2 controls C1 to C4, C6 and C10 and the ten record types.
- **Design choices to review:** one generic `records` table with a JSON body instead of one table
  per record type (keeps the write rules in one place); append-only enforced by SQLite triggers,
  not only by application code.
- **Validation:** 27 store tests, each attempting an action a control forbids. Mutation check:
  disabling C2 and, separately, C4 in the code made 5 tests fail each time, so the tests detect
  the loss of those controls.
- **Reviewed by me:** _(date, what you checked or changed)_

## 2026-12-02: B3 payment intake and Case Engine

- **AI contribution:** Wrote `rent_roll.py`, `payment_intake.py`, `case_engine.py` and
  `tests/test_case_engine.py` from rules R1 to R7 and R10 and the case state table.
- **Defect found by the tests and fixed:** after the owner recorded a payment plan on an escalated
  case, the engine escalated it again on the next run (days overdue still past the limit),
  overruling the owner. Fixed so only a new reason re-escalates (CH-10).
- **AI error in planning, corrected:** the first build log and tracker listed payment intake under
  B4; the Assignment 2 table puts E2 in B3 and E3 in B4.
- **Validation:** full November run matches both answer keys; 13 rule tests; mutation check (V-06).
- **Reviewed by me:** _(date, what you checked or changed)_

## 2026-12-02: B4 message intake and the labeled threads

- **AI contribution:** Wrote the 40 threads and their labels (`scripts/thread_corpus.py`), the
  generator changes, `message_intake.py` and `tests/test_message_intake.py`.
- **Labeling rules written down first** (top of `thread_corpus.py`), so the labels can be checked
  against a rule instead of a judgment call. Two rules were tightened while writing: "the rest" with
  no number is not an amount, and "now" or "next week" is not a date.
- **Still required from me:** read every thread and its labels in `answer_key_threads.csv`; change
  any label I would mark differently and note the change here.
- **Reviewed by me:** _(date, what you checked or changed)_

## 2026-12-02: B5 daily list, workbench and screen

- **AI contribution:** Wrote `queues.py`, `workbench.py`, `demo.py`, `app/workbench_app.py` and
  `tests/test_workbench.py`, and the generated thread table `THREADS.md` (requested by me for review).
- **Checked by looking, not only by tests:** rendered the screen and read the screenshots. Found and
  fixed a display defect the tests did not catch: the sidebar showed the real date as the latest
  import because the demo store used the system clock.
- **Reviewed by me:** _(date, what you checked or changed)_

## 2026-12-02: defects found by me, fixed with AI help

- **Found by me, testing the workbench by hand:** entering a promise and moving the as-of date back
  and forth escalated the case after one broken promise, and a rerun blanked the follow-up date. The
  AI's first walkthrough also told me to use a promise date that had already passed, which is why the
  case showed Promise broken; the engine was right and the instructions were wrong.
- **Found by me, running the tests on Windows:** the screen test failed twice (file lock, then thread
  ownership of the SQLite connection). The AI's first fix addressed the wrong cause; the second error
  message showed the real one.
- **Fix approach:** each defect was first reproduced as a failing test, then fixed, so it cannot come back silently.
- **Reviewed by me:** _(date)_

## 2026-12-02: owner rules from the stakeholder conversation

- **Requirements came from me and the owner:** late on the 4th for rent due the 1st, a broken plan
  leads to a notice, the fee schedule, the tenant-score idea. The AI proposed how to build each one;
  I chose: flag and let the owner decide instead of generating notices; show fees instead of charging
  them; park the tenant score.
- **AI defects caught by tests before delivery:** a decision recorded in the same second as an
  escalation was treated as coming after it (fixed by ordering on the audit log); a promise broken
  while a case was already escalated was not recorded.
- **Reviewed by me:** _(date)_
