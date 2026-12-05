# Validation evidence

Each entry records what was checked, how, when, and what was observed. The report's
validation section cites these IDs. To reproduce the automated checks: `pytest -v`.

| ID | Date | Check | Method | Result |
|---|---|---|---|---|
| V-01 | 2026-12-02 | Synthetic data set is complete and reproducible (B1, NFR-01) | `tests/test_data.py`: every file in the inventory, 80 units, every lease has a file, every payment row and lease has an expected outcome, balances add up, generator is deterministic | 6 of 6 pass. Hand check of answer keys: pending |
| V-02 | 2026-12-02 | Store write rules and audit log (B2: C1, C2, C3, C4, C6, C10) | `tests/test_store.py`: each test attempts an action a control forbids and checks it is refused with exactly one audit event | 27 of 27 pass |
| V-03 | 2026-12-02 | The store tests detect a missing control | Mutation check: disabled the C2 check, then separately the C4 check, and re-ran the suite | 5 failures each time; restored code passes 33 of 33 |

| V-04 | 2026-12-02 | B3 against the answer keys (FR-03, FR-04, FR-17) | Load the rent roll, import the November Zelle file and cash entries, run the Case Engine as of 2026-11-30, compare all 84 leases and every payment row with `answer_key_cases.csv` and `answer_key_payments.csv`; re-import the re-export and the original file | All cases and payments match; repeat imports add nothing and each skip is logged |
| V-05 | 2026-12-02 | Rules R1 to R7 one at a time | 13 tests on a small hand-built lease, including the FR-10 example ($600 promised, $300 paid) and scenario S5 (half promised and paid) | 13 of 13 pass after one fix (CH-10) |
| V-06 | 2026-12-02 | The B3 tests detect broken rules | Mutation check: counted reversed payments (breaks R3), and separately ignored the grace period | 2 failures and 1 failure; restored code passes 54 of 54 |

| V-07 | 2026-12-02 | B4 message intake (FR-05, FR-17, C11) | `tests/test_message_intake.py`: every message the thread key cites attaches to the right tenant and case; 2 unknown numbers held; repeat export adds nothing; a non-company-phone export is refused; call notes and hand-attach | 8 of 8 pass; 62 of 62 overall |

| V-08 | 2026-12-02 | B5 workbench rules (FR-09, FR-11, FR-15, NFR-02, NFR-05, NFR-16) | `tests/test_workbench.py`: daily list holds exactly the Late and Partial cases from the answer key, once each, most urgent first; confirm, correct (prior kept) and reject; manual entry without GenAI drives a follow-up; every owner-only action refused for the reviewer with one audit event (C4); owner decisions close a case or set a plan | 20 of 20 pass |
| V-09 | 2026-12-02 | The workbench screen runs end to end with no AI | Headless Streamlit run: load demo data, show the daily list, switch to reviewer, press an owner-only button, see the refusal. Screenshots of the daily list and a case view checked by eye | Pass; 83 of 83 overall. One display defect fixed (import date used the real clock) |

| V-10 | 2026-12-02 | Hand test of the workbench (Jonathan): enter a promise for C-L078 dated Nov 25 and run the engine on Nov 30, Nov 24 and Nov 26 | By hand in the screen, then replayed as two tests | Two defects found. (1) The same broken promise was counted twice when the run date moved back and forth, so the case escalated after one broken promise. (2) On the next run an escalated case lost its follow-up date. Both fixed; tests `test_same_broken_promise_counts_once_*` and `test_escalated_case_keeps_*`; 87 of 87 pass |
| V-11 | 2026-12-02 | The screen on Windows | `pytest` on Jonathan's Windows machine | Two failures not seen on Linux: the demo reset could not delete the database while earlier connections were open, then could not close a connection opened on another thread. Fixed by one connection per session usable across Streamlit's threads; `test_store_opened_on_one_thread_*` reproduces the second error |

| V-12 | 2026-12-02 | Hand test script, 8 scenarios (Jonathan) | Ran each scenario in the workbench and recorded the result | 6 passed. Scenario 8: the excess-payment queue item stayed open after the excess was applied to December (fixed, `test_excess_queue_item_closes_*`). Scenario 5: the flag and the daily list counted overdue days differently (fixed with CH-17). Earlier hand checks the same night found the Case box jumping to another case after a run (fixed, screen test) and message times out of order inside a thread (generator fixed; all 40 threads checked) |
| V-13 | 2026-12-02 | Owner rules from the stakeholder session (CH-17 to CH-20) | 12 new or rewritten tests: late on the late date; one broken promise escalates with a plain-words flag; a broken payment plan re-escalates after an owner decision and an older decision does not release it; fees across six cases (before late, on the late date, daily accrual, paid in full, paid before late, partial payment); fee decisions leave the state alone | 99 of 99 pass. Mutation check: limit back to 2 (4 failures), late the day after (1), decision order ignored (1) |
| V-14 | 2026-12-03 | B7 extraction, offline (FR-06, FR-08, FR-16; C2, C6, C7, C8; NFR-01, NFR-09, NFR-10, NFR-16) | `tests/test_extraction.py` with fake clients, no network. A "perfect model" that answers each thread with its hand labels, phrased as the prompt asks, is run through the whole pipeline and scored: 100% in both languages, every type. Also: Candidate status only, with model and prompt version; six kinds of malformed reply each refused whole and logged as C7; a firm promise without a date kept as unclear; date and amount resolution; no phone, name or tenant ID in any prompt; gate off without an evaluation, per language, and for a changed model or prompt; outage at the start and part way; no key; adapter error mapping; only E6 imports the adapter; screen button with GenAI down | 31 of 31 pass plus the screen test; 130 of 130 overall (1 skipped until a recorded run is committed) |
| V-15 | 2026-12-03 | The B7 tests detect broken rules | Mutation check, one at a time: gate always on (4 failures); invented message IDs accepted (1); a weekday said on that same day resolved to that day (3); day of month never rolls to the next month (1); no firm-to-unclear downgrade (1); keep calling after an outage (2) | Every mutation caught; restored code passes 130 of 130 |
| V-16 | 2026-12-03 | Outage test (NFR-16) | `scripts/outage_test.py`: extraction against an endpoint that refuses connections, then the Case Engine and daily list; log in `eval/outage-log.md` | Pass: outage reported, nothing written by E6, daily list 20 cases before and after, 38 threads in the manual queue, a hand-entered promise set the follow-up date |
| V-18 | 2026-12-03 | First live run (Jonathan, Windows) | `scripts/evaluate_extraction.py --record` | Stopped before any request was sent: the adapter passed `temperature`, which the installed Anthropic SDK (2.x) does not accept. The offline test had used a fake that accepted any argument. Reproduced by `test_anthropic_client_passes_only_arguments_the_installed_sdk_accepts` (checks the real SDK's signature), then fixed; 131 pass. Without a temperature setting, repeated runs may differ slightly, so each reported run is kept with its recording |
| V-17a | 2026-12-03 | Live extraction quality (NFR-08), Haiku, prompt `extract-v1` (forced tool call) | `scripts/evaluate_extraction.py --record`; 38 threads, 94,326 input + 7,135 output tokens, $0.013, 40 s | English: 10 of 10 firm promises, precision and recall 100%, extraction on. Spanish: 8 of 10, precision 80%, recall 80%, extraction off (the gate worked as designed). Errors: "ahora" (now) read as today's date (ES03); "se la mando" not read as the full rent (ES14); ES06 and ES07 ("le pago el 25" / "le pago el lunes") carry opposite labels in the key for the same wording, a label question for the hand check. Over-proposals outside NFR-08: 9 reason notes where 5 expected (en) |
| V-19 | 2026-12-03 | First Sonnet run (Jonathan) | `--model claude-sonnet-5-5` | Stopped before any thread was extracted: Sonnet rejects a forced tool call (400). Reproduced by `test_anthropic_request_does_not_force_a_tool_call`; the adapter now asks for structured output (a JSON schema) for every model. The prompt's last line changed with it, so the prompt is `extract-v1.1` (same rules) and both models are re-run on it; 132 pass |
| V-17b | 2026-12-03 | Haiku and Sonnet on `extract-v1.1` (structured output), one run each | `scripts/evaluate_extraction.py --record`, then `--model claude-sonnet-5-5` | **Haiku**: English 9 of 10 (precision 100%, recall 90%), Spanish 9 of 10 (100%, 90%); both on; $0.016, 81 s. **Sonnet**: English precision 91% (10 right, 1 wrong), recall 100%, off; Spanish 9 of 10 (100%, 90%), on; $0.265, 80 s. Errors: "half now" read as today's date (Sonnet, EN03); "pay on the 25th" with no amount not read as the full rent (ES06 in both runs, EN06 in Haiku), the label question raised in V-17a. Same rules gave different results across Haiku runs (V-17a vs V-17b): without a temperature setting, single runs vary |
| V-17c | 2026-12-03 | The two v1.1 runs re-scored against the key corrected by CH-27 | `scripts/rescore.py` on both recordings, no API call | Both fail recall in both languages: Haiku 9 of 11 (en) and 9 of 11 (es), precision 100%; Sonnet 10 of 11 with one wrong (en, "half now" read as today) and 9 of 11 (es). Every miss is a promise with a date and no amount, the case v1.1 told the model to call unclear. Shows the rule had to be in the prompt |
| V-17d | 2026-12-03 | Prompt `extract-v2`: Haiku 3 runs, Sonnet 1 run | `scripts/evaluate_extraction.py --record`, 21:5x to 22:02 | **NFR-08 met in every run, both languages, both models: 11 of 11 firm promises, precision 100%, recall 100%.** Haiku $0.017 and about 68 s per run; Sonnet $0.283 and 87 s. Gate on for both languages and both models. Other types vary between runs (table below) |
| V-20 | 2026-12-04 | B8 acceptance tests (FR-07, FR-12, FR-13, FR-14, FR-16; NFR-07, NFR-11, NFR-12) | `tests/test_drafting.py`, 46 tests, plus a screen test; all offline | Pass, 182 tests in all. Every template exists in both languages with the same fields and no legal or fee wording; the longest possible draft is under 320 characters; every draft on the November data is its template word for word. Payment claims from six labeled threads raise a conflict exactly where the records disagree (CH-29), with balances and rent terms unchanged |
| V-21 | 2026-12-04 | The B8 tests detect broken rules | Mutation check, one at a time: R8 ignores balance changes, escalation, or open conflicts; conflicts ignore the claimed amount; arrangement claims ignored; conflicts do not escalate; approval skips the stale check; escalated cases drafted; no duplicate check; no English beside Spanish; a fee mention added to a template; clarifying queue item left open; drafts while a conflict is open; reminders before the late date | All caught. Three were missed on the first pass and got new tests: an open conflict after the owner grants grace; an escalated case with a vague promise; the before-late-date rule (guarded twice, so only breaking both shows). Re-run after CH-32 with 17 mutations, including the new "draft no longer fits" check: all caught |
| V-22 | 2026-12-04 | Defect found by test while writing B8 | `test_fr07_unclear_promise_gets_a_clarifying_question_and_no_date` | The day after the clarifying question was marked sent, a late reminder for the same balance was drafted. Fixed (CH-30) |
| V-23 | 2026-12-04 | Defect found in a dry run of the demo on the November data | Entered L008's vague promise (SMS00011) and L066's promise (SMS00002) by hand, ran the engine | The waiting late reminder blocked L008's clarifying question, and L066's late reminder stayed approvable after the tenant named a date. Reproduced by `test_tenant_reply_replaces_the_waiting_late_reminder` and `test_firm_promise_withdraws_the_waiting_late_reminder`, then fixed (CH-32). After the fix: L008 gets the clarifying question; L066's reminder is withdrawn, and a promise reminder is drafted on the promise date |
| V-24 | 2026-12-04 | Owner view (CH-33) | `tests/test_owner_view.py`, 13 tests including two screen tests; all offline | Pass, 195 tests in all. Month totals add up from the cases; the view writes nothing; every waiting draft is listed for the owner and none in the staff counts; a reviewer's approve and mark-sent are refused and logged; conflicts are listed before other reasons. Six changes to the view's rules made on purpose were each caught after one added test (ordering) |
| V-25 | 2026-12-05 | Owner sees each flag as one plain sentence (CH-34); amounts show as written | `tests/test_owner_view.py`: one sentence per reason from the flag's figures (broken promise, payment claim with and without an amount, arrangement claim, sensitive mention, days overdue, ended lease, payment plan), fallback to the engine message for a flag with no figures, screen shows the sentence with the engine wording under Details. Defect found while building: Streamlit renders text between two `$` signs as math, so L062's flag ("$600 ... $525") and her text ("I sent $600 today ... the other $600") showed garbled on both screens. Reproduced by `test_screen_escapes_dollar_signs_so_amounts_are_not_read_as_math` and `test_screen_escapes_dollar_signs_in_flags_candidates_and_drafts`, then fixed | Pass. Mutation check: 8 rule breaks (wording, plural, fallback, facts dropped by the engine, escaping on each screen, details) all caught; the details check needed a stronger assertion first |
| V-26 | 2026-12-05 | Demo order on the November data (CH-35) | `tests/test_demo.py`: a fresh Nov 30 load leaves the owner nothing to decide; the recorded Haiku v2 replies (no key, no network) plus confirming the candidates fill Decide and Broken promises; the shortcut enters all 62 labeled candidates once, tagged and with the user attached, skips what extraction already proposed, and a second press adds nothing; screen test of the button | Pass. After the shortcut and a Case Engine run: 6 cases to decide (4 payment claims, 2 arrangement claims), 11 broken promises, 7 texts to approve. Mutation check: 5 rule breaks caught; one line that no test could reach was removed |
| V-27 | 2026-12-05 | A demo database from an older version (found by hand: the workbench crashed with `KeyError: 'late_on'` on a database built before CH-17 renamed `late_after`) | `tests/test_demo.py`: builds a database with the old field name; `test_workbench_with_an_old_database_asks_for_a_reload_instead_of_crashing` reproduced the crash, then fixed with `demo.outdated_data`. Both screens now say the database is from an older version and point to Load demo data; nothing is changed in place | Pass, 221 tests. Reloading from the warning works. Mutation check: detection off and the workbench's stop removed are each caught; the owner page reads no `late_on`, so it shows the warning but needs no stop |
| V-28 | 2026-12-05 | Defect found by Jonathan running the demo: Extract, then "Demo: enter the labeled candidates", then the Case Engine gave 4 to decide and 0 broken promises instead of 6 and 11 | Reproduced offline with the recorded replies: the shortcut skipped the 62 candidates the model had proposed (to avoid duplicates), and those stayed unconfirmed, so no promise could break. `test_shortcut_refuses_while_extracted_proposals_wait_for_review` and a screen test failed first; fixed: the shortcut now refuses while proposals wait for review and says to use one path | Pass, 222 tests. Mutation check: removing the refusal, or the screen's handling of it, is each caught |
| V-29 | 2026-12-05 | Defect found in the B9 dry run: after L066's $1,750 arrived and her case closed, the open broken-promise flag (still the owner's to resolve, C4) told the owner "It has not come in" | `test_broken_promise_sentence_stays_true_after_the_tenant_pays` failed first. The sentence now says what happened by the date ("promised $1,750 by Nov 20 and did not pay by then") and adds "Since paid in full." when the case has closed | Pass. Mutation check: removing the paid-in-full note is caught |
| V-30 | 2026-12-05 | B9 demo tool: upload a payments CSV on the workbench (CH-36) | `tests/test_demo.py`: the demo file (`demo_payments_2026-11-30.csv`) matches 2 payments and skips 1 repeat; L066 and L062 close; their waiting drafts are withdrawn because the Case Engine runs with the upload (R8); a second upload adds nothing (R10); a file without the export's columns is refused before anything is written; a file saved by Excel with a byte-order mark imports. Screen test checks the button is off until a file is chosen. Streamlit's test runner cannot attach a file, so the upload on the screen is checked by hand | Pass, 228 tests. Mutation check: 4 rule breaks (no engine run after the upload, byte-order mark kept, column check off, button always on) all caught. Hand check on the screen: pending (Jonathan) |


## Extraction results (B7)

Firm promises (NFR-08: precision at least 95%, recall at least 85%, amount and date both correct), 11 per language. "Re-scored" = the saved run scored against the key after CH-27.

| Prompt | Model | Run | English P / R | Spanish P / R | Gate | Cost |
|---|---|---|---|---|---|---|
| v1 | Haiku 5.5 | 17:30 (key before CH-27, 10 per language) | 100% / 100% | 80% / 80% | en on, es off | $0.013 |
| v1.1 | Haiku 5.5 | 18:25, re-scored | 100% / 82% | 100% / 82% | off, off | $0.016 |
| v1.1 | Sonnet 5.5 | 18:26, re-scored | 91% / 91% | 100% / 82% | off, off | $0.265 |
| v2 | Haiku 5.5 | 3 runs | 100% / 100% each | 100% / 100% each | on, on | $0.017 |
| v2 | Sonnet 5.5 | 22:02 | 100% / 100% | 100% / 100% | on, on | $0.283 |

Other types on v2, recall (type on the right thread), Haiku range over 3 runs and Sonnet's one run. Not gated: each is reviewed beside its message.

| Type | Haiku EN | Haiku ES | Sonnet EN | Sonnet ES |
|---|---|---|---|---|
| Unclear promise | 100% | 83 to 100% | 100% | 100% |
| Reason note | 60 to 80% | 50 to 83% | 60% | 100% |
| Payment claim | 100% | 100% | 100% | 100% |
| Arrangement claim | 100% | 100% | 100% | 100% |
| Sensitive mention | 100% | 50 to 100% | 100% | 100% |

Decision: Haiku 5.5 is the production model (`ANTHROPIC_MODEL`). It meets NFR-08 in all three runs at about 1/17 of Sonnet's cost. Sonnet found more Spanish reason notes and sensitive mentions; a missed one is still in the thread the reviewer reads.

## Observed behavior

- 2026-12-02, workbench as of 2026-11-30: the daily list shows 20 cases (12 Late, 8 Partial), Late
  first, ordered by days overdue. A Spanish-speaking tenant's case shows her text ("Usted me dijo que
  podía pagar el 25...") beside an empty candidate panel, ready for extraction or manual entry.


- 2026-12-04, demo data as of 2026-11-30: 20 late reminders drafted (15 English, 5 Spanish), one per
  Late or Partial case, 114 to 128 characters. L001's reminder cites $1,300 although an unmatched payment
  of $1,300 in the queue is probably hers: the owner should match the queue first.

- 2026-12-05, demo data as of 2026-11-30, shortcut then Case Engine: the owner page lists 24 items
  (6 decide, 11 broken promises, 7 texts). Every flag reads as one sentence, for example "L002 says they
  paid on Nov 16. Records show $0. 2 payments with no tenant could be theirs." The arrangement claims
  read "L041 says owner allowed paying on the 25th. The lease says $1,150 due on the 5th."
- 2026-12-05: every sensitive mention in the answer key (7 threads) is on a tenant whose November rent
  is paid. The Case Engine flags nothing on a Closed case, so none of them reaches the owner. Raised
  with Jonathan as a question for the owner; not changed.

_Notes from running the prototype by hand go here, with the date and what was seen._

## Known limitations so far

- Answer keys are generated by the same script as the data; they count as evidence only after the hand check.
- Late fees appear in the leases but no rule in the design adds them to a balance, so balances exclude late fees.
- A payment dated before its rent period opens is not tested (CH-06).
- Broken promises are counted per rent period (CH-11).
- NFR-08 is measured on 10 firm promises per language (11 after CH-27): one wrong firm promise fails precision, two missed fail recall.
- Results vary between runs of the same model and prompt; reported figures name the run and its recording.
- v1.1 changed only the reply format, so v1.1 results are untuned. v2 adds the CH-27 rule and a plainer statement that "now" is not a date, written after seeing test errors: v2 is partly tuned on the test set, with no held-out threads.
- A promise heard on a phone call is entered by hand; call notes are not sent to the model (CH-26).
- The v2 results are on the same 40 threads that showed the errors v2 was written to fix; there is no held-out set. v1.1 (re-scored) is the untuned result.
- The B7 numbers count as evidence once the thread labels are checked by hand (DATA_INVENTORY.md).
- Reason notes and sensitive mentions vary between runs (50 to 100% recall in Spanish on Haiku); only firm promises are gated.
- The message templates are reviewed by Jonathan (Spanish) but not yet approved by the owner (B9 walkthrough).
- A draft can cite a balance an unmatched payment would change; the draft is withdrawn once the payment is matched and the Case Engine runs.
- A draft's balance is checked against the case as of the last Case Engine run (CH-31).
- Payment-claim matching uses a fixed window (CH-29); a tenant who pays from an unregistered account shows as a conflict plus an unmatched payment.
- The owner page has no sign-in. Both screens run on the owner's own computer (localhost); the owner
  page always acts as the owner, and "only the owner opens it" is an assumption, not a control. A real
  deployment needs per-person accounts. Role checks are still enforced in `workbench.py` (C4, C5).
- The demo shortcut enters the answer key's labels, not the model's. Evidence for extraction comes from
  the evaluation (V-17d); the shortcut only saves the walkthrough from confirming 62 items one by one.
- A sensitive mention (dispute, repair, hardship, legal) on a paid case raises no flag.
- "Load demo data" deletes and rebuilds the database file. On Windows it fails while the owner page
  (port 8502) is running, because that process holds the file open. Demo order: stop the owner page,
  load, then start it again.
