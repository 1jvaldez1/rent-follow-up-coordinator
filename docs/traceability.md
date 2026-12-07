# Traceability

Each requirement from the Assignment 2 report (Section 8.5), traced to what implements it
and what shows it works. "Tests" names the test file or evidence ID in `validation.md`.

Status: Met (tests pass), Partial, Not started, Cut.

## Functional requirements

| ID | Requirement | Elements | Rules, controls | Step | Tests / evidence | Status |
|---|---|---|---|---|---|---|
| FR-01 | Register leases | E1, E4 | C6, X1 | B6 | `test_lease_is_registered_*`, `test_a_registered_lease_is_never_overwritten`, V-34 | Met for lease text inputs (V-34); OCR of paper scans not built |
| FR-02 | Extract rent terms | E1, E4, E8 | C2, C3, C7 | B6 | `tests/test_lease_extraction.py` (candidates only, quotes, arithmetic in code, review), V-34 | Met for lease text inputs (V-35, V-36); OCR of paper scans not built |
| FR-03 | Match and allocate payments | E2, E4, E5 | R2, R3, C1 | B3 | `test_fr03_*`, `test_r2_*`, `test_r3_*`, V-04 | Met |
| FR-04 | Open cases on each due date | E5 | R1 | B3 | `test_fr04_every_case_matches_the_answer_key`, `test_r1_*`, V-04 | Met |
| FR-05 | Import texts and call notes | E3 | C11 | B4 | `test_fr05_*`, `test_call_notes_*`, V-07 | Met |
| FR-06 | Classify promises in a thread | E6 | R4, C2, C7 | B7 | `tests/test_extraction.py`, V-14, V-15, V-17d | Met: V-17d (11 of 11 firm promises, both languages, every run); labels hand-checked, 2 disagreements, re-scored 11 of 12 per language (V-37) |
| FR-07 | Clarify an unclear promise | E5, E6 | R6 | B8 | `test_r6_*`, `test_fr07_*` (no date; clarifying draft awaits approval, linked to the candidate; sending it closes the queue item), V-20 | Met |
| FR-08 | Record reasons neutrally | E6 | C2 | B7 | Prompt asks for a neutral English note with no judgment; `test_perfect_model_*` (reason notes scored by type), V-14 | Met with limits: notes neutral, recall 50 to 83% across Haiku runs (V-17d); the reviewer adds a missed reason |
| FR-09 | Confirm, correct, reject | E4, E8, E9 | C3, C10 | B5 | `test_fr09_*`, `test_c3_*`, V-08 | Met |
| FR-10 | Follow-up from confirmed promises | E5 | R4, R5 | B3 | `test_fr10_*`, `test_r4_*`, `test_r5_*`, V-05 | Met |
| FR-11 | Daily follow-up list | E7, E8 | R9 | B5 | `test_fr11_*`, `test_r9_*`, V-08 | Met |
| FR-12 | Drafts held for owner approval | E5, E6, E8 | R8, C4, C5, C9 | B8 | `test_fr12_*`, `test_r8_*`, `test_c2_drafting_*`, `test_tenant_reply_replaces_*`, `test_firm_promise_withdraws_*`, screen test, V-20, V-21, V-23 | Met: reviewer approval refused and logged; stale draft withdrawn and refused at approval; no send function |
| FR-13 | Flag conflicts | E5, E6, E8 | R7 | B8 | `test_fr13_*` (six labeled payment claims, one arrangement claim; balance and rent roll unchanged), V-20 | Met (CH-29) |
| FR-14 | Flag cases for the owner | E5, E8 | R7 | B8 | `test_r7_*`, `test_broken_payment_plan_*`, `test_fr14_conflict_escalates_*`, `test_promise_broken_on_an_escalated_case_*`, V-13, V-20, V-31 | Met |
| FR-15 | Owner decides and closes | E5, E8, E9 | C4 | B5 | `test_fr15_*`, decision tests in `test_owner_view.py`, V-08, V-33 | Met; the owner decides from his page too (CH-37) |
| FR-16 | English and Spanish | E6, E8 | C9 | B7, B8 | Extraction scored per language (V-14, V-17d); `test_fr16_*`, `test_spanish_promise_reminder_*`, screen test, V-20 | Met: extraction in both languages; Spanish drafts with the English beside them |
| FR-17 | Repeat imports add nothing | E2, E3 | R10 | B3, B4 | `test_fr17_*` (payments and messages), `test_upload_twice_adds_nothing`, V-04, V-07, V-30 | Met |

## Non-functional requirements

| ID | Requirement | Elements | Controls | Step | Tests / evidence | Status |
|---|---|---|---|---|---|---|
| NFR-01 | Privacy | E3, E6 | C11 | B1, B7 | `test_every_file_is_in_the_inventory`, `test_c11_*`, `test_prompt_sends_no_phone_or_tenant_id`, V-01, V-07, V-14 | Met |
| NFR-02 | Security | E8, E9 | C4, C10 | B5 | `test_nfr05_*` (refusal logged at E8), `test_audit_log_is_append_only`, V-08 | Partial: roles enforced in code and refusals logged (V-08); no user sign-in, and reads of a case are not logged |
| NFR-03 | Source traceability | E4 | C6 | B2 | `test_c6_*`, V-02 | Met |
| NFR-04 | Review status | E4, E8 | C2, C3 | B2 | `test_c2_*`, `test_c3_*`, V-02 | Met |
| NFR-05 | Retained human authority | E8 | C4, C5 | B5, B9 | `test_nfr05_*`, screen smoke test, V-08, V-09; owner walkthrough with B9 | Partial: no approval or decision without the owner role (V-08, V-33); no user sign-in; owner walkthrough not held |
| NFR-06 | Response time | E3, E7 | | B9 | | Not started |
| NFR-07 | Readability | E7, E8 | C9 | B8, B9 | `test_nfr07_longest_possible_draft_fits` (320 characters), V-20; owner view lists today's owner actions on one screen, each flag in one plain sentence (CH-33, CH-34, V-24, V-25); 2-minute walkthrough with B9 | Partial: drafts and owner view met; walkthrough pending |
| NFR-08 | AI extraction quality | E6 | C8 | B7 | Scorer `evaluation.score`, `test_nfr08_needs_both_thresholds`; V-17a to V-17d | Met under revised scope: 100% precision in both languages; recall 100% on the original key (V-17d) and 92% after the hand check (V-37); 40 threads instead of the planned 100 (CH-12); no held-out set |
| NFR-09 | AI operating context | E1, E6 | C7 | B6, B7 | `test_only_e6_reaches_the_genai_service`, `test_candidates_are_candidate_status_*` (model and prompt version on every candidate), V-14 | Met for E1 and E6 |
| NFR-10 | Change control | E1, E6 | C8 | B6, B7 | `test_changed_prompt_or_model_needs_a_new_evaluation`, gate per model and prompt version (CH-24), V-14 | Met for E1 and E6: gate per model and prompt version (V-14, V-34 to V-36) |
| NFR-11 | Fair and consistent treatment | E6 | C9 | B8 | `test_nfr11_every_draft_is_its_template_word_for_word`, `test_c9_*` (same fields in both languages), V-20 | Met by test; Spanish wording review and owner approval pending (`REVIEW` in `message_templates.py`) |
| NFR-12 | Legal boundary | E6, E8 | C9 | B8 | `test_nfr12_no_template_has_legal_or_fee_wording`; owner edits recorded (`test_owner_edit_of_draft_is_recorded`), V-20 | Met by test; owner approval of the templates pending |
| NFR-13 | Auditability | E9 | C10 | B2 | `test_every_accepted_write_has_one_audit_event`, `test_audit_log_is_append_only`, V-02 | Met |
| NFR-14 | Lease traceability and accuracy | E1, E4 | C6, C8 | B6 | every term carries its quote (C6); `scripts/evaluate_leases.py` per-field accuracy on 96 leases, gate (C8), V-34 to V-36 | Met: 100% per field on 96 lease text inputs (V-36); OCR not built |
| NFR-15 | Lease extraction scope | E1 | C7 | B6 | the schema has the six terms only; format check refuses any other shape (`test_a_malformed_reply_*`); only E1 and E6 import the adapter (`test_only_e1_and_e6_*`), V-34 | Met |
| NFR-16 | Reliability | E1, E5, E6 | C1 | B7 | Case Engine uses no GenAI (B3); `test_nfr16_manual_entry_works_without_genai`; `test_outage_*`, screen test, `scripts/outage_test.py`, V-14, V-16 | Met |
