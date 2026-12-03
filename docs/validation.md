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

## Observed behavior

- 2026-12-02, workbench as of 2026-11-30: the daily list shows 20 cases (12 Late, 8 Partial), Late
  first, ordered by days overdue. A Spanish-speaking tenant's case shows her text ("Usted me dijo que
  podía pagar el 25...") beside an empty candidate panel, ready for extraction or manual entry.


_Notes from running the prototype by hand go here, with the date and what was seen._

## Known limitations so far

- Answer keys are generated by the same script as the data; they count as evidence only after the hand check.
- Late fees appear in the leases but no rule in the design adds them to a balance, so balances exclude late fees.
- A payment dated before its rent period opens is not tested (CH-06).
- Broken promises are counted per rent period (CH-11).
