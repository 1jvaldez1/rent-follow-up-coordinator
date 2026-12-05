"""E2 Payment Intake: match each payment row to a lease and skip repeats.

What E2 does not do (Assignment 2, Section 7.2): it computes no balance, chooses no
rent period, and never attaches a payment by guess. A sender name that matches no
lease, or more than one, is stored as Unmatched and goes to the manual queue.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

from .store import Actor, Store, User

E2 = Actor("E2")


def normalize(name: str) -> str:
    return " ".join(name.lower().split())


@dataclass
class ImportReport:
    matched: int = 0
    unmatched: int = 0
    reversed: int = 0
    skipped_repeats: int = 0
    problems: list[str] = field(default_factory=list)


def _payer_index(store: Store) -> dict[str, set[str]]:
    """Registered sender name -> lease IDs, over leases that are Current."""
    index: dict[str, set[str]] = {}
    for lease in store.all("lease", status="Current"):
        for name in lease.body.get("payers", []):
            index.setdefault(normalize(name), set()).add(lease.rid)
    return index


def _queue(store: Store, actor: Actor, qid: str, kind: str, body: dict) -> None:
    if store.get("queue_item", qid) is None:
        store.write(actor, "queue_item", qid, "Open", {"kind": kind, **body})


ZELLE_COLUMNS = ("txn_id", "date", "sender_name", "amount", "type", "ref_txn_id")


def import_zelle(store: Store, path: Path) -> ImportReport:
    """Import one Zelle export file (flows 4 and 5)."""
    return import_zelle_text(store, path.name, path.read_text(encoding="utf-8-sig"))


def import_zelle_text(store: Store, source: str, text: str) -> ImportReport:
    """Import the text of a Zelle export (a file on disk or one uploaded on the screen).
    A file without the export's columns is refused whole, before anything is written."""
    rows = list(csv.DictReader(io.StringIO(text)))
    missing = [c for c in ZELLE_COLUMNS if not rows or c not in rows[0]]
    if missing:
        raise ValueError(f"{source} is not a Zelle export: missing column(s) {', '.join(missing)}"
                         if rows else f"{source} has no payment rows")
    report = ImportReport()
    index = _payer_index(store)

    for row in rows:
        txn = row["txn_id"]
        if row["type"] == "ZELLE_REVERSAL":
            continue  # handled after all incoming rows, so the original is present
        # R10 (as changed by CH-05): a transaction ID already stored is a repeat.
        if store.get("payment", txn) is not None:
            store.log_refusal(E2, "import", "payment", txn, "R10", f"already imported; repeated in {source}")
            report.skipped_repeats += 1
            continue
        body = {"payment_id": txn, "source_file": source, "source_row": txn, "date": row["date"],
                "amount": float(row["amount"]), "sender_name": row["sender_name"], "method": "zelle"}
        leases = index.get(normalize(row["sender_name"]), set())
        if len(leases) == 1:
            body["lease_id"] = next(iter(leases))
            store.write(E2, "payment", txn, "Matched", body)
            report.matched += 1
        else:
            reason = "no lease registers this sender" if not leases else "sender registered on several leases"
            body["lease_id"] = None
            body["unmatched_reason"] = reason
            store.write(E2, "payment", txn, "Unmatched", body)
            _queue(store, E2, f"Q-unmatched-{txn}", "unmatched_payment",
                   {"payment_id": txn, "reason": reason})
            report.unmatched += 1

    for row in rows:
        if row["type"] != "ZELLE_REVERSAL":
            continue
        txn, original_id = row["txn_id"], row["ref_txn_id"]
        original = store.get("payment", original_id)
        if original is None:
            _queue(store, E2, f"Q-reversal-{txn}", "reversal_without_payment",
                   {"payment_id": txn, "ref": original_id})
            report.problems.append(f"{txn} reverses unknown payment {original_id}")
            continue
        if original.status == "Reversed":
            store.log_refusal(E2, "import", "payment", original_id, "R10", f"reversal {txn} already applied")
            report.skipped_repeats += 1
            continue
        store.write(E2, "payment", original_id, "Reversed",
                    dict(original.body, reversed_by=txn, reversed_on=row["date"]))
        report.reversed += 1
    return report


def enter_cash(store: Store, owner: User, path: Path) -> ImportReport:
    """Record cash payments the owner entered by hand (through E8, owner role)."""
    report = ImportReport()
    actor = Actor("E8", owner)
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pid = row["entry_id"]
            if store.get("payment", pid) is not None:
                store.log_refusal(actor, "enter_cash", "payment", pid, "R10", "cash entry already recorded")
                report.skipped_repeats += 1
                continue
            store.write(actor, "payment", pid, "Matched", {
                "payment_id": pid, "source_file": path.name, "source_row": pid, "date": row["date"],
                "amount": float(row["amount"]), "lease_id": row["lease_id"], "method": "cash",
                "receipt_no": row["receipt_no"],
            })
            report.matched += 1
    return report


def match_by_hand(store: Store, user: User, payment_id: str, lease_id: str) -> None:
    """A person attaches an Unmatched payment to a lease in the workbench (E8)."""
    actor = Actor("E8", user)
    rec = store.get("payment", payment_id)
    if rec is None or rec.status != "Unmatched":
        raise ValueError(f"{payment_id} is not an unmatched payment")
    store.write(actor, "payment", payment_id, "Matched", dict(rec.body, lease_id=lease_id, matched_by=user.name))
    q = store.get("queue_item", f"Q-unmatched-{payment_id}")
    if q is not None:
        store.write(actor, "queue_item", q.rid, "Done", q.body)
