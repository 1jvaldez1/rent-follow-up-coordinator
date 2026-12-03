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
from datetime import date, datetime, timedelta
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


WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
OPEN_SCENARIOS = ("unpaid", "partial", "reversed", "unknown_sender", "paid_late")


def phone_for(index: int) -> str:
    # 555-01xx numbers are reserved for fiction, so none of these can reach a real person.
    return f"+1-954-555-{100 + index:04d}"


def resolve_date(rule, msg_day: date):
    if rule is None:
        return None
    kind, _, arg = rule.partition(":")
    if kind == "offset":
        return msg_day + timedelta(days=int(arg))
    if kind == "day":
        return date(PERIOD_YEAR, PERIOD_MONTH, int(arg))
    if kind == "next":
        ahead = (WEEKDAYS[arg] - msg_day.weekday()) % 7 or 7
        return msg_day + timedelta(days=ahead)
    raise ValueError(rule)


def build_messages(leases: list[Lease], ckey: list[dict]):
    """Assign each hand-written thread to a tenant who speaks its language and build the
    company-phone export, a repeat export, call notes and the thread answer key.

    Threads that only make sense for a tenant who has not paid ("open") take tenants with
    open November cases first. There are fewer of those than threads (only 6 of 21
    Spanish-speaking tenants), so some threads land on tenants who paid on time. The threads
    exist to evaluate extraction (B7); they are not meant to agree with the payment data.
    """
    from thread_corpus import CALL_NOTES, THREADS

    rng = random.Random(SEED + 1)        # separate stream: the payment data does not change
    scenario = {k["lease_id"]: k["scenario"] for k in ckey}
    current = [l for l in leases if l.status == "Current"]
    phones = {l.lease_id: phone_for(i + 1) for i, l in enumerate(current)}

    pools: dict[tuple[str, bool], list[Lease]] = {}
    for lang in ("en", "es"):
        group = [l for l in current if l.language == lang]
        rng.shuffle(group)
        pools[(lang, True)] = [l for l in group if scenario[l.lease_id] in OPEN_SCENARIOS]
        pools[(lang, False)] = [l for l in group if scenario[l.lease_id] not in OPEN_SCENARIOS]

    def take(lang: str, wants_open: bool) -> Lease:
        first, second = pools[(lang, wants_open)], pools[(lang, not wants_open)]
        return (first or second).pop(0)

    export, key_rows, assigned, table = [], [], [], []
    msg_counter = 0
    for t in sorted(THREADS, key=lambda t: not t["open"]):   # open threads pick first
        lease = take(t["lang"], t["open"])
        assigned.append((t["id"], lease.lease_id))
        half = int(round(lease.rent / 2 / 25) * 25)
        amounts = {"rent": lease.rent, "half": half, "rest": lease.rent - half}
        ids, days = [], []
        last = None                                   # time of the previous message in this thread
        for offset, direction, text in t["msgs"]:
            msg_counter += 1
            mid = f"SMS{msg_counter:05d}"
            day = min(lease.due_date + timedelta(days=offset), AS_OF)
            # Times only move forward inside a thread: a reply on the same day comes 4 to 90 minutes
            # after the message before it. (The first version gave each message an unrelated hour, so
            # a tenant's reply could sort before the owner's question.)
            if last is not None and last.date() == day:
                stamp = last + timedelta(minutes=4 + (msg_counter * 17) % 87)
            else:
                stamp = datetime(day.year, day.month, day.day, 9 + (msg_counter * 7) % 9, (msg_counter * 13) % 60)
            last = stamp
            export.append({"message_id": mid, "phone": phones[lease.lease_id],
                           "timestamp": stamp.isoformat(timespec="seconds"),
                           "direction": direction,
                           "text": text.format(rent=f"${lease.rent:,}", half=f"${half:,}",
                                               rest=f"${lease.rent - half:,}")})
            ids.append(mid)
            days.append(day)
        table.append({"thread": t["id"], "lang": t["lang"], "lease": lease.lease_id,
                      "messages": [r for r in export if r["message_id"] in ids], "labels": []})
        if not t["labels"]:
            key_rows.append({"thread_id": t["id"], "lease_id": lease.lease_id, "language": t["lang"],
                             "case_id": f"C-{lease.lease_id}-{PERIOD}", "type": "NONE", "amount": "",
                             "date": "", "message_ids": " ".join(ids), "note": "no candidate expected"})
        for lab in t["labels"]:
            first_msg = lab["msgs"][0]
            amount = lab.get("amount")
            amount = amounts.get(amount, amount) if amount is not None else ""
            when = resolve_date(lab.get("date"), days[first_msg])
            key_rows.append({"thread_id": t["id"], "lease_id": lease.lease_id, "language": t["lang"],
                             "case_id": f"C-{lease.lease_id}-{PERIOD}", "type": lab["type"],
                             "amount": amount, "date": when.isoformat() if when else "",
                             "message_ids": " ".join(ids[i] for i in lab["msgs"]),
                             "note": lab.get("note", "")})
            table[-1]["labels"].append(key_rows[-1])

    # Two texts from numbers no lease registers: E3 must hold them, never guess (FR-05).
    for i, text in enumerate(["Hi is the 2 bedroom still available?", "Hola, quién es? me llegó este número"]):
        msg_counter += 1
        export.append({"message_id": f"SMS{msg_counter:05d}", "phone": f"+1-954-555-{190 + i:04d}",
                       "timestamp": f"2026-11-{12 + i:02d}T15:00:00", "direction": "in", "text": text})

    export.sort(key=lambda r: (r["timestamp"], r["message_id"]))
    reexport = [dict(r) for r in export[-5:]]                  # repeat-import test (FR-17)

    notes = []
    for i, n in enumerate(CALL_NOTES):
        lease = pools[("en", True)][i] if len(pools[("en", True)]) > i else pools[("en", False)][i]
        day = min(lease.due_date + timedelta(days=n["offset"]), AS_OF)
        notes.append({"note_id": f"CALL{i + 1:03d}", "lease_id": lease.lease_id,
                      "timestamp": f"{day.isoformat()}T17:30:00", "text": n["text"]})
    phone_rows = [{"lease_id": lid, "phone": p} for lid, p in phones.items()]
    return export, reexport, notes, key_rows, phone_rows, table


def write_threads_md(path: Path, table: list[dict]) -> None:
    """A readable view of the threads and their expected labels, for the hand check."""
    def cell(text: str) -> str:
        return text.replace("|", "\\|")

    lines = [
        "# Text threads and expected labels",
        "",
        "Generated by `scripts/generate_data.py` from `scripts/thread_corpus.py`. Do not edit by hand:",
        "change a label in `thread_corpus.py` and re-run the generator. Labeling rules are at the top of",
        "`thread_corpus.py`. Tick **OK** when you agree with every label in the row.",
        "",
        "| Thread | Lease | Messages | Expected labels | OK |",
        "|---|---|---|---|---|",
    ]
    for t in sorted(table, key=lambda t: t["thread"]):
        msgs = "<br>".join(
            f"`{m['message_id']}` {m['timestamp'][5:10]} **{'Tenant' if m['direction'] == 'in' else 'Owner'}:** {cell(m['text'])}"
            for m in t["messages"])
        labels = []
        for k in t["labels"]:
            bits = [f"**{k['type']}**"]
            if k["amount"] != "":
                bits.append(f"${k['amount']:,}" if isinstance(k["amount"], int) else f"${k['amount']}")
            if k["date"]:
                bits.append(k["date"])
            if k["note"]:
                bits.append(f"_{cell(k['note'])}_")
            labels.append(" · ".join(bits) + f" ({k['message_ids']})")
        lines.append(f"| {t['thread']} ({t['lang']}) | {t['lease']} | {msgs} | "
                     f"{'<br>'.join(labels) or '_none expected_'} | ☐ |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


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
| `answer_key_cases.csv` | Generated | Expected November case per lease as of {as_of}, with no promises confirmed |
| `tenant_phones.csv` | Generated (555-01xx fictional numbers) | Phone number registered per current lease, used by message intake (E3) |
| `company_phone_export_2026-11.csv` | Hand-written threads (`scripts/thread_corpus.py`) assigned to tenants | Text export from the company phone, input to E3 |
| `company_phone_export_2026-11_repeat.csv` | Copy of the last 5 messages | Repeat-import test for messages (R10, FR-17) |
| `call_notes_2026-11.csv` | Hand-written | Call notes the owner types in |
| `answer_key_threads.csv` | Hand-written labels in `scripts/thread_corpus.py` | Expected candidates per thread, used to evaluate extraction (B7, NFR-08) |
| `THREADS.md` | Generated from the two files above | Readable table of each thread beside its expected labels, for the hand check |

## Counts

- Leases: {n_leases} ({n_current} current, {n_ended} ended before November)
- Units: 80 (four units have both an ended and a current lease)
- Spanish-preferring tenants: {n_es}
- Zelle rows: {n_zelle}; re-export rows: {n_reexport}; cash entries: {n_cash}

## Text threads

- {n_threads} threads ({n_threads_en} English, {n_threads_es} Spanish), {n_labels} expected candidates,
  plus 2 messages from unregistered numbers.
- Threads are assigned to tenants by language. Threads that only make sense for a tenant who has not
  paid go first to tenants with open November cases, but there are not enough of those (only 6 of 21
  Spanish-speaking tenants), so some threads sit on tenants who paid on time. The threads evaluate
  extraction; they are not meant to agree with the payment data.

## Scenario mix (current leases)

{scenario_table}

## Hand check

The answer keys were produced by the generator, so they must be checked by a person before
they are used as evidence. Record the check here.

- [ ] `answer_key_cases.csv` checked by hand (date, initials):
- [ ] `answer_key_payments.csv` checked by hand (date, initials):
- [ ] `answer_key_threads.csv` checked by hand against the message text (date, initials):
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

    export, reexport, notes, tkey, phone_rows, table = build_messages(leases, ckey)
    write_threads_md(out / "THREADS.md", table)
    mfields = ["message_id", "phone", "timestamp", "direction", "text"]
    write_csv(out / "tenant_phones.csv", phone_rows, ["lease_id", "phone"])
    write_csv(out / "company_phone_export_2026-11.csv", export, mfields)
    write_csv(out / "company_phone_export_2026-11_repeat.csv", reexport, mfields)
    write_csv(out / "call_notes_2026-11.csv", notes, ["note_id", "lease_id", "timestamp", "text"])
    write_csv(out / "answer_key_threads.csv", tkey,
              ["thread_id", "lease_id", "language", "case_id", "type", "amount", "date", "message_ids", "note"])

    current = [l for l in leases if l.status == "Current"]
    (out / "DATA_INVENTORY.md").write_text(INVENTORY.format(
        seed=SEED, as_of=AS_OF.isoformat(), n_leases=len(leases), n_current=len(current),
        n_ended=len(leases) - len(current), n_es=sum(l.language == "es" for l in leases),
        n_zelle=len(zelle), n_reexport=len(reexport), n_cash=len(cash),
        scenario_table="\n".join(f"- `{name}`: {n}" for name, n in SCENARIOS),
        n_threads=len({r["thread_id"] for r in tkey}),
        n_threads_en=len({r["thread_id"] for r in tkey if r["language"] == "en"}),
        n_threads_es=len({r["thread_id"] for r in tkey if r["language"] == "es"}),
        n_labels=sum(r["type"] != "NONE" for r in tkey),
    ), encoding="utf-8")
    print(f"Wrote {len(leases)} leases, {len(zelle)} Zelle rows, {len(cash)} cash entries to {out}")


if __name__ == "__main__":
    main()
