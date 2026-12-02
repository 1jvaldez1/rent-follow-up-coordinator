# Data inventory

Every file in this folder is synthetic. It was produced by `scripts/generate_data.py`
(seed 4010) and contains no real tenant, lease, payment or message (NFR-01, control C11).
Names are random combinations of common first and last names.

| File | Source | Purpose |
|---|---|---|
| `leases/L###.txt` | Generated from one lease template | Input to lease intake (E1, stretch step B6) |
| `rent_roll.csv` | Generated with the leases | Answer key for the six rent terms; loaded as the confirmed rent roll in B3 |
| `payers.csv` | Generated | Sender names registered per lease, used by payment intake (E2) |
| `payments_zelle_2026-11.csv` | Generated | November Zelle export, input to E2 |
| `payments_zelle_2026-11_reexport.csv` | Copy of the last 6 November rows | Repeat-import test (R10, FR-17) |
| `cash_entries_2026-11.csv` | Generated | Cash payments the owner enters by hand |
| `answer_key_payments.csv` | Generated | Expected status and lease for every payment row |
| `answer_key_cases.csv` | Generated | Expected November case per lease as of 2026-11-30 |

## Counts

- Leases: 84 (80 current, 4 ended before November)
- Units: 80 (four units have both an ended and a current lease)
- Spanish-preferring tenants: 23
- Zelle rows: 70; re-export rows: 6; cash entries: 4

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

- [ ] `answer_key_cases.csv` checked by hand (date, initials):
- [ ] `answer_key_payments.csv` checked by hand (date, initials):
