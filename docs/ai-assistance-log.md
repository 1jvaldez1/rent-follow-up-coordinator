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
