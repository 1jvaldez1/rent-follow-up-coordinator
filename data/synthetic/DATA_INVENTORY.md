# Data inventory

Every file in this folder is synthetic. It was produced by `scripts/generate_data.py`
(seed 4010) and contains no real tenant, lease, payment or message (NFR-01, control C11).
Names are random combinations of common first and last names.

| File | Source | Purpose |
|---|---|---|
| `leases/L###.txt` | Generated from one lease template | Input to lease intake (E1, B6); scored against `rent_roll.csv` |
| `lease_scans/L085.txt` to `L096.txt`, `answer_key_leases.csv` | Built Dec 6 on the owner's lease form (kept outside the repository), synthetic tenants; landlord, company and phone replaced by placeholders | B6 evaluation and the Leases tab: each scan as text, with a cover sheet added at intake; the key gives the six terms and what each scan tests. Street names are real Broward County streets; house numbers and tenants are invented. Key checked by Jonathan against all 12 scans on 2026-12-06 |
| `rent_roll.csv` | Generated with the leases | Answer key for the six rent terms; loaded as the confirmed rent roll in B3 |
| `payers.csv` | Generated | Sender names registered per lease, used by payment intake (E2) |
| `payments_zelle_2026-11.csv` | Generated | November Zelle export, input to E2 |
| `payments_zelle_2026-11_reexport.csv` | Copy of the last 6 November rows | Repeat-import test (R10, FR-17) |
| `demo_payments_2026-11-30.csv` | Hand-written for the B9 walkthrough | Payments that arrive during the demo (upload on the workbench): L066's $1,750 and L062's remaining $675, plus one row already imported (ZL70015) to show a repeat skipped |
| `cash_entries_2026-11.csv` | Generated | Cash payments the owner enters by hand |
| `answer_key_payments.csv` | Generated | Expected status and lease for every payment row |
| `answer_key_cases.csv` | Generated | Expected November case per lease as of 2026-11-30, with no promises confirmed |
| `tenant_phones.csv` | Generated (555-01xx fictional numbers) | Phone number registered per current lease, used by message intake (E3) |
| `company_phone_export_2026-11.csv` | Hand-written threads (`scripts/thread_corpus.py`) assigned to tenants | Text export from the company phone, input to E3 |
| `company_phone_export_2026-11_repeat.csv` | Copy of the last 5 messages | Repeat-import test for messages (R10, FR-17) |
| `call_notes_2026-11.csv` | Hand-written | Call notes the owner types in |
| `answer_key_threads.csv` | Hand-written labels in `scripts/thread_corpus.py` | Expected candidates per thread, used to evaluate extraction (B7, NFR-08) |
| `THREADS.md` | Generated from the two files above | Readable table of each thread beside its expected labels, for the hand check |

## Counts

- Leases: 84 (80 current, 4 ended before November)
- Units: 80 (four units have both an ended and a current lease)
- Spanish-preferring tenants: 23
- Zelle rows: 70; re-export rows: 5; cash entries: 4

## Text threads

- 40 threads (20 English, 20 Spanish), 62 expected candidates,
  plus 2 messages from unregistered numbers.
- Threads are assigned to tenants by language. Threads that only make sense for a tenant who has not
  paid go first to tenants with open November cases, but there are not enough of those (only 6 of 21
  Spanish-speaking tenants), so some threads sit on tenants who paid on time. The threads evaluate
  extraction; they are not meant to agree with the payment data.

## Scenario mix (current leases)

- `paid_on_time`: 46
- `paid_late`: 6
- `partial`: 8
- `unpaid`: 8
- `cash`: 4
- `relative_pays`: 2
- `overpaid`: 2
- `reversed`: 2
- `unknown_sender`: 2

## Hand check

The answer keys were produced by the generator, so they must be checked by a person before
they are used as evidence. Record the check here.

- [x] `answer_key_cases.csv` checked by hand (2026-12-06, JV): all 38 non-routine cases; no
  disagreements. The 46 paid-on-time cases were not checked.
- [x] `answer_key_payments.csv` checked by hand (2026-12-06, JV): all 26 rows with a note (unmatched,
  reversed, reversal, cash, re-export repeats, paid after grace); no disagreements. The 54 routine
  matched rows were not checked.
- [x] `answer_key_threads.csv` checked by hand against the message text (2026-12-06, JV): all 40
  threads. Agree with 38. Disagree with EN17 and ES17 (V-37); the key was left unchanged.
