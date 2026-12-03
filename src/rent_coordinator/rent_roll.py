"""Load the reviewed rent roll into the store.

Until GenAI lease extraction (E1, build step B6) exists, the six rent terms come from
data/synthetic/rent_roll.csv. They still enter through the same path the design gives
extracted terms: E1 writes each term as a Candidate with its source, and a person
confirms it in E8. That keeps controls C2 and C3 in force for the loader too.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from .store import Actor, Store, User

TERMS = ("rent", "due_day", "grace_days", "late_fee", "start_date", "end_date")
TERM_FIELDS = {  # the lease clause each term comes from (C6 source link)
    "rent": "2. RENT", "due_day": "2. RENT", "grace_days": "3. GRACE PERIOD",
    "late_fee": "4. LATE FEE", "start_date": "1. TERM", "end_date": "1. TERM",
}
INT_TERMS = {"rent", "due_day", "grace_days", "late_fee"}


def load_rent_roll(store: Store, data_dir: Path, reviewer: User, owner: User) -> int:
    """Register every lease, propose its terms (E1), and confirm them (E8, reviewer).

    Leases the rent roll lists as Ended are marked Ended by the owner (C4).

    Returns the number of leases loaded.
    """
    payers: dict[str, list[str]] = defaultdict(list)
    with (data_dir / "payers.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            payers[row["lease_id"]].append(row["sender_name"])

    phones: dict[str, str] = {}
    if (data_dir / "tenant_phones.csv").exists():
        with (data_dir / "tenant_phones.csv").open(encoding="utf-8") as f:
            phones = {row["lease_id"]: row["phone"] for row in csv.DictReader(f)}

    e1, e8 = Actor("E1"), Actor("E8", reviewer)
    n = 0
    with (data_dir / "rent_roll.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            lid = row["lease_id"]
            store.write(e1, "lease", lid, "Current", {
                "unit_id": row["unit_id"], "tenant_id": row["tenant_id"], "language": row["language"],
                "source_file": row["source_file"], "payers": payers.get(lid, []),
                "phone": phones.get(lid),
            })
            for term in TERMS:
                value = int(row[term]) if term in INT_TERMS else row[term]
                body = {"lease_id": lid, "term": term, "value": value,
                        "source": {"file": row["source_file"], "field": TERM_FIELDS[term]}}
                store.write(e1, "rent_term", f"{lid}:{term}", "Candidate", body)
                store.write(e8, "rent_term", f"{lid}:{term}", "Confirmed", body)
            if row["status"] == "Ended":
                store.write(Actor("E8", owner), "lease", lid, "Ended",
                            store.get("lease", lid).body)
            n += 1
    return n


def confirmed_terms(store: Store, lease_id: str) -> dict | None:
    """The lease's six terms if every one is Confirmed or Corrected, else None (rule R1)."""
    terms = {}
    for term in TERMS:
        rec = store.get("rent_term", f"{lease_id}:{term}")
        if rec is None or rec.status not in ("Confirmed", "Corrected"):
            return None
        terms[term] = rec.body["value"]
    return terms
