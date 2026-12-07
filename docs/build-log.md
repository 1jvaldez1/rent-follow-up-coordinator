# Build log

Build order and done-when conditions come from the Assignment 2 report, Section 8.2.
B7 was moved ahead of B6 (see [changes-from-design.md](changes-from-design.md), CH-01).

Status: Done, In progress, Not started, Cut.

| Step | Build | Done when | Status | Evidence |
|---|---|---|---|---|
| B1 | Synthetic data and answer keys | Data inventory lists a source for every file (NFR-01); every answer key checked by hand | Done; hand check 2026-12-06: all threads, all non-routine cases and payments (V-37) | `data/synthetic/`, V-01, V-07 |
| B2 | E4 store with write rules, E9 audit log | Forbidden writes for C1, C2, C3, C6 refused; every write produces one audit event (NFR-03, NFR-04, NFR-13) | Done | V-02, V-03 |
| B3 | E2 Payment Intake and E5 Case Engine, with the rent roll loaded from the answer key | FR-03, FR-04, FR-10, FR-17 tests match the answer key | Done (FR-17 for messages comes with B4) | V-04, V-05, V-06 |
| B4 | E3 Message Intake | FR-05, FR-17 tests pass; unknown numbers are held | Done | V-07 |
| B5 | E7 daily list, E8 workbench, roles, manual entry | FR-09, FR-11, FR-15 pass; reviewer attempts at owner actions refused (NFR-02, NFR-05) | Done | V-08, V-09 |
| Checkpoint | Friday noon | B5 runs end to end with no AI; otherwise B6 is cut | Met early (Wed night) | V-09 |
| B7 | E6 extraction of promises, reason notes, claims | FR-06, FR-08, FR-16 pass; NFR-08 thresholds per language; outage test (NFR-16) | Done 2026-12-03: NFR-08 met in both languages (Haiku 3 runs, Sonnet 1); Haiku chosen. Hand check of labels pending | V-14 to V-19 |
| B8 | E6 template drafting, conflicts, escalation | FR-07, FR-12, FR-13, FR-14 pass; templates reviewed in both languages (NFR-11, NFR-12) | Done 2026-12-04 except the template review: Spanish by Jonathan, approval by the owner at B9 | V-20 to V-23 |
| B6 | E1 GenAI lease extraction | FR-01, FR-02 pass; at least 95% correct per field on 30 leases (NFR-14, NFR-15) | Done Dec 6 (CH-38, CH-39): 100% per field on 96 leases | V-34 to V-36 |
| B9 | End-to-end run | S1 to S5 and acceptance conditions pass; NFR-06 timing; owner walkthrough (NFR-07) | Not started | |

## Session notes

### 2026-12-02
- Repo set up; packaging, license, environment template.
- B1 generator written and run. Two generator defects found and fixed before commit
  (see `ai-assistance-log.md`).
- B2 store and audit log written; 27 store tests pass; mutation check done (V-03).

### 2026-12-02 (evening)
- Corrected the step labels: B3 is E2 Payment Intake with E5 Case Engine; B4 is E3 Message Intake
  (as in the Assignment 2 table). The first version of this log had payments under B4.
- B3 built: rent-roll loader, payment intake (Zelle matching, cash entry, reversals, repeats, hand
  matching) and the Case Engine (R1 to R7 except R7 conflicts). 21 new tests; all 54 pass.
- One defect found by the tests and fixed: an owner decision on an escalated case was overruled on
  the next run because the days-overdue condition escalated it again (see CH-10).

### 2026-12-02 (late evening)
- Wrote 40 labeled text threads (20 English, 20 Spanish; 62 expected candidates) in
  `scripts/thread_corpus.py`, with written labeling rules at the top of the file. The generator now
  also writes phone numbers, the company-phone export, a repeat export, call notes and
  `answer_key_threads.csv`. The payment data and its answer keys are unchanged.
- B4 built: message intake (company-phone exports only, unknown numbers held, repeats skipped,
  call notes, attach by hand). 8 new tests; all 62 pass.

### 2026-12-02 (night)
- B5 built: E7 daily list, manual queues and import status (`queues.py`); E8 workbench actions with
  a role check before every write (`workbench.py`); the Streamlit screen (`app/workbench_app.py`);
  a shared demo loader (`demo.py`). 21 new tests including a headless run of the screen; all 83 pass.
- Screen checked by eye (screenshots): daily list ordered by urgency; case view shows messages
  beside candidates. Fixed: the demo stamped imports with the real date instead of the as-of date.
- Added `data/synthetic/THREADS.md`, a generated table of every thread beside its labels, for the
  hand check.
- The B5 checkpoint condition (end to end with no AI) is met two days early.

### 2026-12-02 (late night)
- Hand testing of the workbench found two Case Engine defects (V-10) and the Windows runs found two
  screen defects (V-11). All four are fixed and covered by tests; 87 pass.

### 2026-12-02 (after midnight)
- Hand test script run (V-12); two defects fixed.
- Owner's rules from the follow-up conversation built (CH-17 to CH-20, stakeholder-notes.md):
  late on the late date, one broken promise escalates, plain-words flags, late fees shown not charged.
  Tenant score parked (CH-21). 99 tests pass.

### 2026-12-03 (afternoon)
- B7 built (extraction half of E6): the GenAI adapter (`llm.py`: Claude API, Ollama, recorded
  replay), the versioned prompt (`extraction_prompt.py`, `extract-v1`), E6 extraction with the
  format check and the gate (`extraction.py`), the scorer (`evaluation.py`), and two scripts:
  `scripts/evaluate_extraction.py` (the only code that calls the API) and `scripts/outage_test.py`.
- The screen has an "Extract from new texts" button; each candidate shows the model, prompt
  version and the words it came from. Unextracted threads show in Manual queues.
- 31 new tests plus one screen test, all offline; 130 pass. Six rules broken on purpose were each
  caught (V-15). The outage test passes against a real refused connection (V-16).
- Next: the live evaluation on Haiku, then Sonnet (V-17), after the thread labels are checked by hand.

### 2026-12-03 (evening)
- Live runs: Haiku v1, then Haiku and Sonnet on v1.1 (V-17a, V-17b). Two adapter defects found by the
  live runs and fixed with tests first (V-18 `temperature`, V-19 forced tool call).
- Label rule decided (CH-27); EN07 and ES07 relabeled. Prompt `extract-v2`. `scripts/rescore.py`
  re-scores saved runs against the current key without calling the API. 133 tests pass.
- v2 evaluated: Haiku 3 runs and Sonnet 1 run, all 11 of 11 firm promises in both languages (V-17d).
  Haiku kept as the production model on cost. B7 done; B8 next.

### 2026-12-04 (after midnight)
- B8 built: message templates in English and Spanish (`message_templates.py`, `templates-v1`), drafting
  (`drafting.py`), R7 conflicts and R8 withdrawal in the Case Engine, the stale check at approval, and
  drafts on the daily list and the case screen (approve, edit, mark sent). Drafts are filled by code,
  not GenAI (CH-28).
- 46 new tests plus a screen test; 182 pass. Mutation check: every broken rule caught after three new
  tests (V-21). One defect found by test and fixed (V-22, CH-30). A dry run of the demo found that a
  waiting late reminder blocked the clarifying question and survived a firm promise (V-23, CH-32); fixed.
- Left for B9: Spanish wording review, owner approval of the templates, how often to repeat a reminder.

### 2026-12-04 (night)
- Owner view (CH-33): John's day at a glance, a second screen on the same database
  (`streamlit run app/owner_app.py --server.port 8502`). The month's totals, then Decide, Broken promises,
  Texts to approve, Approved to send, and the staff's work as counts. Only the owner texts tenants.
- 13 new tests including two screen tests; 195 pass (V-24). Built as a shell from the mockup; wording and
  details to settle next.

### 2026-12-05 (afternoon)
- Owner view details. Flags now keep the figures behind their message (`facts`), and the owner view
  turns them into one plain sentence ("L062 says they paid $600 on Nov 9. Records show $525.") with the
  engine's wording under Details (CH-34). Defect found while doing it: Streamlit read text between two
  `$` signs as math, so a flag or tenant text with two amounts showed garbled, on both screens (V-25).
- Demo order (CH-35). A fresh Nov 30 load leaves Decide and Broken promises empty. Two ways to fill
  them, both tested: the real path with no key (`LLM_PROVIDER=recorded`, the saved Haiku v2 replies),
  and a workbench shortcut that enters the 62 labeled candidates through manual entry, tagged
  "demo answer key" (V-26). After either and a Case Engine run: 6 to decide, 11 broken promises.
- Sign-in for the owner page: not built; stated as a known limitation.
- 23 new tests; 218 pass, 3 skipped. Mutation check: 13 rule breaks, all caught after one stronger assertion; one line no test could reach was removed.

### 2026-12-05 (afternoon, continued)
- Fixed the crash on an old demo database (`KeyError: 'late_on'`): both screens check the database
  format first and ask for a reload (V-27). 3 new tests; 221 pass, 3 skipped.
- Jonathan's demo run showed 4 to decide and 0 broken promises: Extract followed by the demo shortcut
  left the model's 62 proposals unconfirmed. The shortcut now refuses while proposals wait for review
  (V-28). The two demo paths are either/or. 222 pass, 3 skipped.

### 2026-12-05 (late afternoon): B9 demo tools
- Upload a payments CSV on the workbench (CH-36): import, then the Case Engine and drafting run.
  Demo file `data/synthetic/demo_payments_2026-11-30.csv`: L066 pays $1,750, L062 pays the other $675,
  and one row repeats (V-30).
- The dry run found that the owner page told John "It has not come in" after L066 had paid; wording fixed
  (V-29).
- 228 pass, 3 skipped. Hand check of the upload on the screen pending.

### 2026-12-05 (night): demo dry run fixes
- Jonathan's dry run lost L062's broken promise when the engine ran between confirmations: an escalated
  case flagged new conflicts but not new broken promises (V-31). Fixed.
- The owner's page now takes a decision from a list instead of a free note (CH-37); the workbench shows
  what he decided. Building it found that grace with no amount crashed the Case Engine (V-32). Fixed.
- 240 pass, 3 skipped.

### 2026-12-06 (early morning): README
- Code frozen at 240 tests (all five Dec 5 commits pushed). README completed: setup, both screens,
  GenAI with no key (recorded replies), the November 30 walkthrough with expected results, the demo
  shortcut, extraction evaluation, repository layout, known limitations. Every number in the
  walkthrough was checked by running its steps on the recorded replies. `.env.example` points the
  replay option at the v2 recording.

### 2026-12-06 (afternoon): B6 lease extraction
- Jonathan decided lease extraction is in scope after all (CH-38). Built `lease_extraction.py` (E1,
  prompt `lease-v1`), 12 scans of the owner's lease form with an answer key, `scripts/evaluate_leases.py`,
  a Leases tab in the workbench, and 25 tests.
  265 pass, 3 skipped. A first set of invented lease wordings was replaced by scans of the owner's form
  once Jonathan pointed to it. Next: Jonathan's evaluation run with the API.
- First evaluation with Claude (V-35): rent, due day, grace and late fee right on all 96 leases; start
  date 95%, end date 98%, all from the form's "Term to" wording. With the owner's permission the form
  now says "Term from" (CH-39); scans rebuilt; evaluation to re-run with the same prompt.
- Re-run on the revised form (V-36): 100% on every field, all 96 leases, same untuned prompt; gate on.
  A replay test now checks the recording reproduces those scores. The promise-extraction replay test
  no longer picks up lease recordings (it had skipped one as "older prompt version").

### 2026-12-06 (night): case view layout
- After the code freeze, a display-only change requested by Jonathan: in the workbench case view, each
  section (messages, payments, candidates, flags, messages to the tenant, owner decision) is in its own
  bordered box with a heading, so the candidates no longer blend into the page. No rule, action or role
  check changed; 266 tests pass, 3 skipped.
