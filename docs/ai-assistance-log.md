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
- **Reviewed by me:** Ran the tests on my Windows machine. I replaced the commits the AI had made
  with my own, so that every commit in the repository is one I made and I know exactly what went in
  and when. Every later step followed the same rule.

## 2026-12-02: B3 payment intake and Case Engine

- **AI contribution:** Wrote `rent_roll.py`, `payment_intake.py`, `case_engine.py` and
  `tests/test_case_engine.py` from rules R1 to R7 and R10 and the case state table.
- **Defect found by the tests and fixed:** after the owner recorded a payment plan on an escalated
  case, the engine escalated it again on the next run (days overdue still past the limit),
  overruling the owner. Fixed so only a new reason re-escalates (CH-10).
- **AI error in planning, corrected:** the first build log and tracker listed payment intake under
  B4; the Assignment 2 table puts E2 in B3 and E3 in B4.
- **Validation:** full November run matches both answer keys; 13 rule tests; mutation check (V-06).
- **Reviewed by me:** Ran the tests on Windows (the first run failed on a missing
  `tests/__init__.py`; 54 passed after the fix); had the AI walk me through the rule-based flow on
  lease L022 before moving on.

## 2026-12-02: B4 message intake and the labeled threads

- **AI contribution:** Wrote the 40 threads and their labels (`scripts/thread_corpus.py`), the
  generator changes, `message_intake.py` and `tests/test_message_intake.py`.
- **Labeling rules written down first** (top of `thread_corpus.py`), so the labels can be checked
  against a rule instead of a judgment call. Two rules were tightened while writing: "the rest" with
  no number is not an amount, and "now" or "next week" is not a date.
- **Still required from me:** read every thread and its labels in `answer_key_threads.csv`; change
  any label I would mark differently and note the change here.
- **Reviewed by me:** Read all 40 threads and their labels. I disagree with EN17 and ES17: "the rest
  on the 28th" after a named amount, agreed by the owner, is the rent minus that amount and should
  be a firm promise. Key left unchanged because the code and data were frozen; the effect is
  re-scored in V-37.

## 2026-12-02: B5 daily list, workbench and screen

- **AI contribution:** Wrote `queues.py`, `workbench.py`, `demo.py`, `app/workbench_app.py` and
  `tests/test_workbench.py`, and the generated thread table `THREADS.md` (requested by me for review).
- **Checked by looking, not only by tests:** rendered the screen and read the screenshots. Found and
  fixed a display defect the tests did not catch: the sidebar showed the real date as the latest
  import because the demo store used the system clock.
- **Reviewed by me:** Tested the workbench by hand (a promise on C-L078, running the engine on Nov
  30, 24 and 26), which found V-10, then ran an 8-scenario hand-test script (V-12).

## 2026-12-02: defects found by me, fixed with AI help

- **Found by me, testing the workbench by hand:** entering a promise and moving the as-of date back
  and forth escalated the case after one broken promise, and a rerun blanked the follow-up date. The
  AI's first walkthrough also told me to use a promise date that had already passed, which is why the
  case showed Promise broken; the engine was right and the instructions were wrong.
- **Found by me, running the tests on Windows:** the screen test failed twice (file lock, then thread
  ownership of the SQLite connection). The AI's first fix addressed the wrong cause; the second error
  message showed the real one.
- **Fix approach:** each defect was first reproduced as a failing test, then fixed, so it cannot come back silently.
- **Reviewed by me:** These defects are my own findings (V-10, V-11); after the fixes I ran the
  8-scenario hand-test script on the workbench (V-12).

## 2026-12-02: owner rules from the stakeholder conversation

- **Requirements came from me and the owner:** late on the 4th for rent due the 1st, a broken plan
  leads to a notice, the fee schedule, the tenant-score idea. The AI proposed how to build each one;
  I chose: flag and let the owner decide instead of generating notices; show fees instead of charging
  them; park the tenant score.
- **AI defects caught by tests before delivery:** a decision recorded in the same second as an
  escalation was treated as coming after it (fixed by ordering on the audit log); a promise broken
  while a case was already escalated was not recorded.
- **Reviewed by me:** Relayed the owner's four points; chose to flag broken promises for him instead
  of generating a notice, to show late fees instead of charging them, and to park the tenant score;
  approved the written spec before it was built.

## 2026-12-03: B7 GenAI adapter and promise extraction

- **Decisions made by me (before the code):** Claude API through one adapter, Ollama kept as a
  setting; my own API key with a $5 limit, kept only in my `.env`; develop on Haiku, evaluate on
  Haiku and Sonnet; tests stay offline; only synthetic data is sent.
- **AI contribution:** wrote `llm.py`, `extraction_prompt.py` (prompt `extract-v1`), `extraction.py`,
  `evaluation.py`, `scripts/evaluate_extraction.py`, `scripts/outage_test.py`, the screen button and
  `tests/test_extraction.py`. Proposed that the model report how a date was said and the code compute
  the date (CH-22), refusing a malformed reply whole (CH-23), and the gate file (CH-24).
- **Prompt:** written for this project. Its two examples are invented and are not in the labeled set,
  so the evaluation does not test the model on examples it was shown.
- **Defects found before delivery:** the AI's first test helper built every date form at once and
  crashed on a weekday; the test counts assumed 64 candidates, but the key's 64 rows include 2
  "none expected" rows (62 candidates; CH-12 corrected).
- **Defect found by me on the first live run:** the adapter passed a `temperature` setting that the
  installed SDK does not accept, so the script crashed before sending anything. The AI's offline test
  could not catch it because its fake accepted any argument. Now tested against the real SDK's
  signature (V-18).
- **Second defect, found on the Sonnet run:** the AI chose a forced tool call to guarantee a JSON reply;
  Sonnet 5.5 rejects it. Switched to structured output for both models, which made a prompt version
  `extract-v1.1` with the same rules (V-19). Lesson: the adapter's request was tested against a fake,
  never against each model it would run on.
- **Label decision (mine):** a dated promise with no amount means the full rent (CH-27). The AI found
  that the key labeled the same wording two ways and showed the errors; I chose the rule. The AI
  proposed keeping "the rest" as unclear, which I accepted.
- **Prompt v2:** states my rule, and says plainly that "now" is not a date. The second change was
  prompted by test errors, so v2 is partly tuned on the test set; v1.1 is reported as the untuned result.
  The AI first wrote a v2 example ("my hours got cut") that was too close to test thread EN03; replaced.
- **Validation:** offline tests and six mutation checks (V-14, V-15); outage test against a real
  refused connection (V-16). The live evaluation (V-17) uses my labels, which I check by hand first.
- **Reviewed by me:** Ran every live evaluation on my own API key (v1, v1.1 and v2 on Haiku; v1.1
  and v2 on Sonnet); the live runs exposed V-18 and V-19; decided the labeling rule CH-27; agreed to
  Haiku 5.5 as the production model.

## 2026-12-04: B8 drafting, conflicts and draft withdrawal

- **From my design (Assignment 2):** R8 (withdraw a draft when a payment changes its balance, a conflict
  opens, or the case is escalated), C9 (drafts only from owner-approved templates, no legal wording),
  FR-13 (flag a conflict without changing any value), NFR-07 (320 characters), NFR-11, NFR-12.
- **Decision I asked for:** start B8 the same night B7 finished.
- **AI contribution:** wrote `message_templates.py`, `drafting.py`, the conflict and withdrawal rules in
  `case_engine.py`, the approval check, the screen section and `tests/test_drafting.py`. Proposed
  filling templates by code instead of by the GenAI service (CH-28), the payment-claim matching window
  (CH-29), and checking staleness again at approval (CH-31).
- **Template wording:** drafted by the AI in English and Spanish (formal "usted"). To be checked by me
  for natural Spanish and approved by the owner before it counts as "owner-approved" (C9).
- **Defects found before delivery:** an older test built a draft with no balance, which the new rule
  correctly treated as stale (test updated); a late reminder was drafted the day after a clarifying
  question went out (V-22, CH-30). The mutation check found three rules with no test that would catch
  them breaking; tests added (V-21). The AI's dry run of the demo, before handing me a demo script, found
  that its own one-draft-per-case rule blocked the clarifying question (V-23); fixed with tests first (CH-32).
- **Reviewed by me:** Asked whether Spanish drafts could be AI-written; kept fixed templates for
  both languages after weighing NFR-11; put the Spanish template approval on hold because the owner
  does not read Spanish.

## Owner view (CH-33), 2026-12-04
- **Idea:** mine. The owner needs a day at a glance, not the staff's full workbench.
- **AI contribution:** a mockup of the screen, then `owner_view.py`, `app/owner_app.py` and
  `tests/test_owner_view.py`. My change to the mockup: only the owner texts tenants, so he approves,
  sends from the company phone and marks it sent; staff never sends.
- **Reviewed by me:** The owner view was my idea; I asked for a mockup before any code and changed
  it so that only the owner approves and sends texts to tenants.

## Owner view details and demo order (CH-34, CH-35), 2026-12-05
- **Decisions:** mine. Both demo paths (scripted with the recorded replies, and a shortcut button);
  no sign-in on the owner page, stated as a limitation.
- **AI contribution:** the plain sentences (`owner_view.plain_sentence`, figures kept on each flag by the
  Case Engine), the `$` escaping on both screens, `demo.enter_labeled_candidates` and its button, and the
  tests (failing first). The AI found that the recorded Haiku replies run the real extraction with no key,
  that both screens garbled text with two `$` amounts (V-25), and that no sensitive mention in the
  answer key reaches the owner because those tenants have paid.
- **Wording choice to check:** the AI kept lease IDs, not tenant names, in the sentences because the
  store keeps tenants by ID (C11).
- **Reviewed by me:** Ran both screens on the November demo data with the recorded replies; that run
  is where I found the demo shortcut defect (V-28).

## Old-database crash (V-27), 2026-12-05
- **Found by:** me, running the workbench on a database from before the `late_after` rename.
- **AI contribution:** the failing tests (an old-format database built on purpose), `demo.outdated_data`
  and the warning on both screens. Nothing is migrated in place; the demo data is reloaded.
- **Reviewed by me:** I hit this crash first, on a demo database built before the field rename
  (reported Dec 2, fixed Dec 5).

## Demo shortcut defect (V-28), 2026-12-05
- **Found by:** me, running the demo: Extract, then the shortcut, gave 4 to decide and 0 broken promises.
- **Cause:** the AI's shortcut skipped candidates the model had proposed, which then stayed unconfirmed,
  and its demo instructions said "confirm candidates (or press the Demo button)" without saying the two
  paths don't mix. Reproduced as a failing test; the shortcut now refuses and says what to do.
- **Reviewed by me:** Found by me running the demo (4 to decide and 0 broken promises instead of 6
  and 11).

## B9: payments upload (CH-36), and the paid-up wording (V-29), 2026-12-05
- **Plan:** mine (decided Dec 4): a payment arrives live during the walkthrough.
- **AI contribution:** `import_zelle_text` with the column check, `workbench.upload_payments`, the
  uploader on the screen, the demo file and tests (failing first). The AI's dry run found its own
  sentence from earlier today was wrong once the tenant paid (V-29).
- **Reviewed by me:** Checked the upload by hand on the screen in the full dry run (2 matched, 1
  already imported), the part the screen test cannot attach a file for.

## Dry-run fixes and the owner's decision form (V-31 to V-33, CH-37), 2026-12-05
- **Found by:** me (the missing L062 broken promise in the dry run). Decision mine: a list of decisions
  on John's page rather than letting staff record them for him.
- **AI contribution:** the reproduction across click orders, the engine fix, `decide_on_flag` and the form,
  the workbench line showing his decision, the tests (failing first). Building the form exposed the
  grace-without-amount crash (V-32).
- **Reviewed by me:** Found V-31 in the dry run (L062's broken promise missing after a Run between
  confirmations) and checked L062 step by step with the AI until the cause was clear.

## B6 lease extraction (CH-38), 2026-12-06
- **Decision:** mine: lease extraction is in scope. Same split as B7: the model reads, code computes.
- **AI contribution:** `lease_extraction.py`, the prompt, the 12 scans and their answer key,
  the evaluation script, the tests (and the mutation check). The AI caught one error in its own key
  (L086 grace 5 -> 6) before any test ran.
- **Correction by me:** the AI first wrote 12 leases with invented wordings; I pointed it to the owner's
  lease form, and the set was rebuilt on it.
- **To check by me:** the 12 scans and `answer_key_leases.csv` line by line.
- **Reviewed by me:** Pointed the AI to the owner's real lease form; checked the 12 scans and their
  answer key line by line; ran both live evaluations (V-35, V-36); got the owner's permission for
  "Term from"; extracted and confirmed L085 by hand in the Leases tab.
