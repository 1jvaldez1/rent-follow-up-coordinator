"""Load the synthetic November data into a store, the same way every time.

Used by the workbench screen (Load demo data) and by the end-to-end tests, so the demo and
the evidence run the same steps: rent roll -> payments -> cash -> messages -> call notes -> Case Engine.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Optional

from .case_engine import CaseEngine
from .message_intake import add_call_notes, import_messages
from .payment_intake import enter_cash, import_zelle
from .rent_roll import load_rent_roll
from .store import Store, User
from .workbench import enter_candidate

DATA = Path(__file__).resolve().parents[2] / "data" / "synthetic"
OWNER = User("owner", "owner")
REVIEWER = User("reviewer", "reviewer")


def load_november(store: Store, data_dir: Path = DATA, as_of: date = date(2026, 11, 30)) -> dict:
    return {
        "leases": load_rent_roll(store, data_dir, REVIEWER, OWNER),
        "zelle": import_zelle(store, data_dir / "payments_zelle_2026-11.csv"),
        "cash": enter_cash(store, OWNER, data_dir / "cash_entries_2026-11.csv"),
        "messages": import_messages(store, data_dir / "company_phone_export_2026-11.csv"),
        "notes": add_call_notes(store, OWNER, data_dir / "call_notes_2026-11.csv"),
        "engine": CaseEngine(store).run(as_of),
    }


class ReviewPending(Exception):
    """The shortcut and GenAI extraction are two ways to the same point; they do not mix."""

    def __init__(self, waiting: int):
        self.waiting = waiting
        super().__init__(f"{waiting} candidate(s) from GenAI extraction are waiting for review")


def enter_labeled_candidates(store: Store, user: User, data_dir: Path = DATA) -> int:
    """Demo shortcut: enter the hand-labeled candidates (answer_key_threads.csv) through the normal
    manual-entry action, as staff would during an outage. Stands in for GenAI extraction plus staff
    review when there is no time to confirm 60 items one by one. Each entry is tagged
    source="demo answer key", so the audit log tells it apart from a person's own entry.
    Refuses (ReviewPending) while GenAI proposals wait for review: use one path or the other.
    Skips a candidate already in the store (same case, type, messages, amount and date; one text can
    hold two promises). Returns how many it entered."""
    waiting = len(store.all("candidate", status="Candidate"))
    if waiting:
        # Skipping what the model proposed would leave those proposals unconfirmed: the demo then
        # showed 4 to decide and no broken promises. Refuse instead and say what to do.
        raise ReviewPending(waiting)

    def key(case_id, ctype, mids, amount, when):
        return case_id, ctype, tuple(mids or []), float(amount) if amount else None, when or None

    have = {key(c.body.get("case_id"), c.body.get("type"), c.body.get("message_ids"), c.body.get("amount"),
                c.body.get("date")) for c in store.all("candidate")}
    n = 0
    with (data_dir / "answer_key_threads.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["type"] == "NONE":                       # a thread labeled as holding nothing
                continue
            mids = row["message_ids"].split()
            k = key(row["case_id"], row["type"], mids, row["amount"], row["date"])
            if k in have or store.get("case", row["case_id"]) is None:
                continue
            enter_candidate(store, user, row["case_id"], row["type"], mids,
                            float(row["amount"]) if row["amount"] else None, row["date"] or None,
                            row["note"], source="demo answer key")
            n += 1
    return n


# Fields a case must have in the current format. A database built by an older version of the
# prototype (before CH-17 renamed late_after to late_on) lacks them and crashed the screens.
CASE_FIELDS = ("late_on",)


def outdated_data(store: Store) -> Optional[str]:
    """None if the database matches this version; otherwise a sentence saying it must be rebuilt.
    Read only: an old database is never changed in place, the person reloads the demo data."""
    for c in store.all("case"):
        missing = [k for k in CASE_FIELDS if k not in c.body]
        if missing:
            return (f"This database was built by an older version of the prototype (case {c.rid} has no "
                    f"{', '.join(missing)}).")
    return None
