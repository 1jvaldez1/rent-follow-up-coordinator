"""Build step B1: generate the synthetic development data and its answer keys.

Everything written here is invented. No real tenant, lease, payment or message
is used (NFR-01, control C11). The output is deterministic (fixed seed), so the
answer keys can be checked by hand once and stay valid.

Outputs (data/synthetic/):
  leases/L###.txt                 one lease per tenant, filled from one template
  rent_roll.csv                   the six rent terms per lease (answer key for B6)
  payers.csv                      sender names registered for Zelle matching
  payments_zelle_2026-11.csv      November Zelle export
  payments_zelle_2026-11_reexport.csv  a later export that repeats some rows (R10)
  cash_entries_2026-11.csv        cash payments the owner enters by hand
  answer_key_payments.csv         expected outcome for every payment row
  answer_key_cases.csv            expected November case per lease, as of 2026-11-30
  DATA_INVENTORY.md               source and purpose of every file

Usage: python scripts/generate_data.py [--out data/synthetic]
"""

from __future__ import annotations

import argparse
import csv
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

SEED = 4010
PERIOD = "2026-11"
PERIOD_YEAR, PERIOD_MONTH = 2026, 11
AS_OF = date(2026, 11, 30)

FIRST_EN = ["James", "Ashley", "Michael", "Brittany", "Kevin", "Tiffany", "Brandon", "Danielle",
            "Tyrone", "Megan", "Derek", "Shanice", "Cody", "Latoya", "Travis", "Courtney"]
FIRST_ES = ["Yolanda", "Ramon", "Marisol", "Luis", "Altagracia", "Jose", "Yesenia", "Rafael",
            "Daniela", "Wilson", "Carmen", "Hector", "Rosanna", "Miguel", "Esperanza", "Julio"]
LAST_EN = ["Johnson", "Williams", "Brown", "Davis", "Miller", "Wilson", "Moore", "Taylor",
           "Anderson", "Thomas", "Jackson", "White", "Harris", "Martin", "Thompson", "Walker"]
LAST_ES = ["Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez", "Perez", "Sanchez",
           "Ramirez", "Torres", "Rivera", "Gomez", "Diaz", "Reyes", "Cruz", "Morales", "Ortiz"]

# How the 80 current leases behave in November. Counts sum to 80.
SCENARIOS = [
    ("paid_on_time", 46),    # full Zelle payment on or before the due date
    ("paid_late", 6),        # full payment after due date + grace
    ("partial", 8),          # one payment of 40-70% of rent
    ("unpaid", 8),           # nothing received
    ("cash", 4),             # paid in cash, entered by the owner
    ("relative_pays", 2),    # paid by a registered second payer (e.g. a relative)
    ("overpaid", 2),         # pays more than rent; excess goes to the manual queue (R2)
    ("reversed", 2),         # payment arrives, then is reversed (R3)
    ("unknown_sender", 2),   # paid from a name that is not registered (held, never guessed)
]
N_ENDED = 4                  # past tenants whose leases ended before November


@dataclass
class Lease:
    lease_id: str
    unit_id: str
    tenant_id: str
    tenant_name: str
    language: str
    rent: int
    due_day: int
    grace_days: int
    late_fee: int
    start: date
    end: date
    status: str                       # Current or Ended
    scenario: str = ""
    payers: list[str] = field(default_factory=list)

    @property
    def due_date(self) -> date:
        return date(PERIOD_YEAR, PERIOD_MONTH, self.due_day)

    @property
    def late_after(self) -> date:
        return self.due_date + timedelta(days=self.grace_days)


LEASE_TEMPLATE = """RESIDENTIAL LEASE AGREEMENT (SYNTHETIC SAMPLE - NOT A REAL LEASE)

Lease ID: {lease_id}
Premises: Unit {unit_id}
Tenant: {tenant_name} (Tenant ID {tenant_id})
Landlord: Sample Rentals LLC

1. TERM. This lease begins on {start} and ends on {end}.

2. RENT. Tenant shall pay monthly rent of ${rent:,}.00, due on day {due_day} of each month.

3. GRACE PERIOD. Rent received within {grace_days} days after the due date is not late.

4. LATE FEE. Rent received after the grace period is subject to a late fee of ${late_fee}.00.

5. PAYMENT. Rent may be paid by Zelle to the Landlord's registered account or in cash
   against a written receipt.

Signed by Landlord and Tenant on {start}.
"""


def build_leases(rng: random.Random) -> list[Lease]:
    scenario_list = [name for name, n in SCENARIOS for _ in range(n)]
    rng.shuffle(scenario_list)
    used_names: set[str] = set()
    leases: list[Lease] = []

    def new_name(language: str) -> str:
        while True:
            if language == "es":
                name = f"{rng.choice(FIRST_ES)} {rng.choice(LAST_ES)}"
            else:
                name = f"{rng.choice(FIRST_EN)} {rng.choice(LAST_EN)}"
            if name not in used_names:
                used_names.add(name)
                return name

    for i in range(80):
        language = "es" if rng.random() < 0.35 else "en"
        # One-year leases that started between Dec 2025 and Oct 2026, so every
        # current lease covers all of November 2026.
        start_year, start_month = rng.choice([(2025, 12)] + [(2026, m) for m in range(1, 11)])
        start = date(start_year, start_month, 1)
        lease = Lease(
            lease_id=f"L{i + 1:03d}",
            unit_id=f"U{i + 1:03d}",
            tenant_id=f"T{i + 1:03d}",
            tenant_name=new_name(language),
            language=language,
            rent=rng.randrange(950, 2250, 25),
            due_day=rng.choice([1, 1, 1, 5, 5, 10, 15]),
            grace_days=rng.choice([3, 5, 5]),
            late_fee=rng.choice([50, 75, 100]),
            start=start,
            end=date(start.year + 1, start.month, 1) - timedelta(days=1),
            status="Current",
            scenario=scenario_list[i],
        )
        lease.payers = [lease.tenant_name]
        if lease.scenario == "relative_pays":
            lease.payers.append(new_name(language))
        leases.append(lease)

    # Past tenants on four of the same units (turnover): ended before November.
    for j in range(N_ENDED):
        unit = leases[j * 7]
        language = "es" if rng.random() < 0.35 else "en"
        leases.append(Lease(
            lease_id=f"L{81 + j:03d}",
            unit_id=unit.unit_id,
            tenant_id=f"T{81 + j:03d}",
            tenant_name=new_name(language),
            language=language,
            rent=unit.rent - 50,
            due_day=1,
            grace_days=5,
            late_fee=50,
            start=date(2024, 3, 1),
            end=date(2025, 2, 28),
            status="Ended",
            scenario="ended",
        ))
    return leases


def build_payments(rng: random.Random, leases: list[Lease]):
    """Return (zelle_rows, reexport_rows, cash_rows, payment_key, case_key)."""
    zelle: list[dict] = []
    cash: list[dict] = []
    pkey: list[dict] = []
    ckey: list[dict] = []
    txn_counter = 70000

    def zelle_row(day: date, sender: str, amount: int, kind="ZELLE_IN", ref="") -> dict:
        nonlocal txn_counter
        # Keep every row inside the test month. A payment dated before the period
        # opens would have no open balance to apply to and would go to the manual
        # queue under R2, which is a different scenario from paying on time.
        day = max(day, date(PERIOD_YEAR, PERIOD_MONTH, 1))
        txn_counter += rng.randint(1, 9)
        return {"txn_id": f"ZL{txn_counter}", "date": day.isoformat(), "sender_name": sender,
                "amount": f"{amount:.2f}", "type": kind, "ref_txn_id": ref, "memo": "rent"}

    for lease in leases:
        if lease.status != "Current":
            continue
        rent, due, late_after = lease.rent, lease.due_date, lease.late_after
        paid, state, note = 0, "Late", ""
        s = lease.scenario

        if s in ("paid_on_time", "relative_pays"):
            day = due - timedelta(days=rng.randint(0, 3))
            sender = lease.payers[-1]
            row = zelle_row(day, sender, rent)
            zelle.append(row)
            pkey.append({"source": "zelle", "txn_id": row["txn_id"], "expected_status": "Matched",
                         "expected_lease_id": lease.lease_id, "note": "registered second payer" if s == "relative_pays" else ""})
            paid, state = rent, "Closed"
        elif s == "paid_late":
            day = late_after + timedelta(days=rng.randint(1, 6))
            row = zelle_row(day, lease.tenant_name, rent)
            zelle.append(row)
            pkey.append({"source": "zelle", "txn_id": row["txn_id"], "expected_status": "Matched",
                         "expected_lease_id": lease.lease_id, "note": "after grace"})
            paid, state = rent, "Closed"
            note = "was Late before payment"
        elif s == "partial":
            amount = int(round(rent * rng.uniform(0.4, 0.7) / 25) * 25)
            day = due + timedelta(days=rng.randint(0, 8))
            row = zelle_row(day, lease.tenant_name, amount)
            zelle.append(row)
            pkey.append({"source": "zelle", "txn_id": row["txn_id"], "expected_status": "Matched",
                         "expected_lease_id": lease.lease_id, "note": ""})
            paid, state = amount, "Partial"
        elif s == "unpaid":
            paid, state = 0, "Late"
        elif s == "cash":
            day = due + timedelta(days=rng.randint(-2, 2))
            entry_id = f"CASH-{lease.lease_id}"
            cash.append({"entry_id": entry_id, "date": day.isoformat(), "lease_id": lease.lease_id,
                         "amount": f"{rent:.2f}", "entered_by": "owner", "receipt_no": f"R{rng.randint(100, 999)}"})
            pkey.append({"source": "cash", "txn_id": entry_id, "expected_status": "Matched",
                         "expected_lease_id": lease.lease_id, "note": "manual cash entry"})
            paid, state = rent, "Closed"
        elif s == "overpaid":
            extra = rng.choice([50, 100, 200])
            day = due - timedelta(days=1)
            row = zelle_row(day, lease.tenant_name, rent + extra)
            zelle.append(row)
            pkey.append({"source": "zelle", "txn_id": row["txn_id"], "expected_status": "Matched",
                         "expected_lease_id": lease.lease_id,
                         "note": f"excess {extra} beyond all open balances goes to the manual queue (R2)"})
            paid, state = rent, "Closed"
            note = f"excess {extra} to manual queue"
        elif s == "reversed":
            day = due
            row = zelle_row(day, lease.tenant_name, rent)
            rev = zelle_row(day + timedelta(days=rng.randint(2, 4)), lease.tenant_name, -rent,
                            kind="ZELLE_REVERSAL", ref=row["txn_id"])
            zelle.extend([row, rev])
            pkey.append({"source": "zelle", "txn_id": row["txn_id"], "expected_status": "Reversed",
                         "expected_lease_id": lease.lease_id, "note": "reversed by " + rev["txn_id"]})
            pkey.append({"source": "zelle", "txn_id": rev["txn_id"], "expected_status": "Reversal",
                         "expected_lease_id": lease.lease_id, "note": "reverses " + row["txn_id"]})
            paid, state = 0, "Late"
            note = "payment reversed (R3)"
        elif s == "unknown_sender":
            stranger = f"{rng.choice(FIRST_EN + FIRST_ES)} {rng.choice(['Okafor', 'Nguyen', 'Bianchi', 'Kowalski'])}"
            row = zelle_row(due, stranger, rent)
            zelle.append(row)
            pkey.append({"source": "zelle", "txn_id": row["txn_id"], "expected_status": "Unmatched",
                         "expected_lease_id": "", "note": f"sender not registered; true payer is {lease.lease_id}"})
            paid, state = 0, "Late"
            note = "payment held as Unmatched until matched by hand"

        ckey.append({
            "lease_id": lease.lease_id, "period": PERIOD, "due_date": due.isoformat(),
            "late_after": late_after.isoformat(), "amount_due": rent, "expected_paid": paid,
            "expected_balance": rent - paid, "expected_state": state, "scenario": s, "note": note,
        })

    # Ended leases must not produce a November case (R1).
    for lease in leases:
        if lease.status == "Ended":
            ckey.append({"lease_id": lease.lease_id, "period": PERIOD, "due_date": "", "late_after": "",
                         "amount_due": 0, "expected_paid": 0, "expected_balance": 0,
                         "expected_state": "NO_CASE", "scenario": "ended", "note": "lease ended 2025-02-28"})

    zelle.sort(key=lambda r: (r["date"], r["txn_id"]))
    # A re-export in December repeats the last 6 November rows plus 2 new December rows.
    repeats = [dict(r) for r in zelle[-6:]]
    for r in repeats:
        pkey.append({"source": "zelle_reexport", "txn_id": r["txn_id"], "expected_status": "SkippedDuplicate",
                     "expected_lease_id": "", "note": "already imported (R10)"})
    reexport = repeats
    return zelle, reexport, cash, pkey, ckey


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


INVENTORY = """# Data inventory

Every file in this folder is synthetic. It was produced by `scripts/generate_data.py`
(seed {seed}) and contains no real tenant, lease, payment or message (NFR-01, control C11).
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
| `answer_key_cases.csv` | Generated | Expected November case per lease as of {as_of} |

## Counts

- Leases: {n_leases} ({n_current} current, {n_ended} ended before November)
- Units: 80 (four units have both an ended and a current lease)
- Spanish-preferring tenants: {n_es}
- Zelle rows: {n_zelle}; re-export rows: {n_reexport}; cash entries: {n_cash}

## Scenario mix (current leases)

{scenario_table}

## Hand check

The answer keys were produced by the generator, so they must be checked by a person before
they are used as evidence. Record the check here.

- [ ] `answer_key_cases.csv` checked by hand (date, initials):
- [ ] `answer_key_payments.csv` checked by hand (date, initials):
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/synthetic")
    out = Path(ap.parse_args().out)
    (out / "leases").mkdir(parents=True, exist_ok=True)

    rng = random.Random(SEED)
    leases = build_leases(rng)
    zelle, reexport, cash, pkey, ckey = build_payments(rng, leases)

    for lease in leases:
        (out / "leases" / f"{lease.lease_id}.txt").write_text(LEASE_TEMPLATE.format(
            lease_id=lease.lease_id, unit_id=lease.unit_id, tenant_name=lease.tenant_name,
            tenant_id=lease.tenant_id, start=lease.start.isoformat(), end=lease.end.isoformat(),
            rent=lease.rent, due_day=lease.due_day, grace_days=lease.grace_days, late_fee=lease.late_fee,
        ), encoding="utf-8")

    write_csv(out / "rent_roll.csv", [{
        "lease_id": l.lease_id, "unit_id": l.unit_id, "tenant_id": l.tenant_id, "tenant_name": l.tenant_name,
        "language": l.language, "status": l.status, "rent": l.rent, "due_day": l.due_day,
        "grace_days": l.grace_days, "late_fee": l.late_fee, "start_date": l.start.isoformat(),
        "end_date": l.end.isoformat(), "source_file": f"leases/{l.lease_id}.txt",
    } for l in leases], ["lease_id", "unit_id", "tenant_id", "tenant_name", "language", "status", "rent",
                         "due_day", "grace_days", "late_fee", "start_date", "end_date", "source_file"])
    write_csv(out / "payers.csv", [{"lease_id": l.lease_id, "sender_name": p}
                                    for l in leases if l.status == "Current" for p in l.payers],
              ["lease_id", "sender_name"])
    zfields = ["txn_id", "date", "sender_name", "amount", "type", "ref_txn_id", "memo"]
    write_csv(out / "payments_zelle_2026-11.csv", zelle, zfields)
    write_csv(out / "payments_zelle_2026-11_reexport.csv", reexport, zfields)
    write_csv(out / "cash_entries_2026-11.csv", cash, ["entry_id", "date", "lease_id", "amount", "entered_by", "receipt_no"])
    write_csv(out / "answer_key_payments.csv", pkey, ["source", "txn_id", "expected_status", "expected_lease_id", "note"])
    write_csv(out / "answer_key_cases.csv", ckey, ["lease_id", "period", "due_date", "late_after", "amount_due",
                                                   "expected_paid", "expected_balance", "expected_state", "scenario", "note"])

    current = [l for l in leases if l.status == "Current"]
    (out / "DATA_INVENTORY.md").write_text(INVENTORY.format(
        seed=SEED, as_of=AS_OF.isoformat(), n_leases=len(leases), n_current=len(current),
        n_ended=len(leases) - len(current), n_es=sum(l.language == "es" for l in leases),
        n_zelle=len(zelle), n_reexport=len(reexport), n_cash=len(cash),
        scenario_table="\n".join(f"- `{name}`: {n}" for name, n in SCENARIOS),
    ), encoding="utf-8")
    print(f"Wrote {len(leases)} leases, {len(zelle)} Zelle rows, {len(cash)} cash entries to {out}")


if __name__ == "__main__":
    main()
