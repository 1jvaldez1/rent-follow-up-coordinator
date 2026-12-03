"""E3 Message Intake: attach each text and call note to a tenant and skip repeats.

What E3 does (Assignment 2, Section 7.2): it accepts exports from the company phone only
(control C11), attaches each message to the tenant whose lease registers that number, and
holds a message from an unknown number instead of guessing. It does not read the text;
extraction is E6's job.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .store import Actor, Store, User

E3 = Actor("E3")
COMPANY_PHONE_PREFIX = "company_phone_export"


class NotCompanyPhoneExport(ValueError):
    pass


@dataclass
class MessageReport:
    attached: int = 0
    unmatched: int = 0
    skipped_repeats: int = 0


def _phone_index(store: Store) -> dict[str, str]:
    """Registered phone number -> lease ID, over Current leases."""
    return {l.body["phone"]: l.rid for l in store.all("lease", status="Current") if l.body.get("phone")}


def case_for(lease_id: str, timestamp: str) -> str:
    """The rent period a message belongs to: the month it was sent in."""
    return f"C-{lease_id}-{timestamp[:7]}"


def import_messages(store: Store, path: Path) -> MessageReport:
    """Import one text export from the company phone (flows 6 and 7)."""
    if not path.name.startswith(COMPANY_PHONE_PREFIX):
        # C11: only the company phone's exports are accepted, never a personal phone's.
        store.log_refusal(E3, "import", "message", path.name, "C11", "not a company-phone export")
        raise NotCompanyPhoneExport(f"{path.name}: E3 accepts company-phone exports only")

    report = MessageReport()
    phones = _phone_index(store)
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            mid = row["message_id"]
            if store.get("message", mid) is not None:        # R10
                store.log_refusal(E3, "import", "message", mid, "R10", f"already imported; repeated in {path.name}")
                report.skipped_repeats += 1
                continue
            body = {"message_id": mid, "source_export": path.name, "time": row["timestamp"],
                    "sender": "tenant" if row["direction"] == "in" else "owner",
                    "channel": "text", "phone": row["phone"], "text": row["text"]}
            lease_id = phones.get(row["phone"])
            if lease_id is None:
                store.write(E3, "message", mid, "Unmatched", dict(body, lease_id=None, case_id=None))
                qid = f"Q-unknown-number-{mid}"
                store.write(E3, "queue_item", qid, "Open", {"kind": "unknown_number", "message_id": mid,
                                                           "phone": row["phone"]})
                report.unmatched += 1
                continue
            lease = store.get("lease", lease_id)
            store.write(E3, "message", mid, "Attached", dict(
                body, lease_id=lease_id, tenant_id=lease.body.get("tenant_id"),
                language=lease.body.get("language"), case_id=case_for(lease_id, row["timestamp"])))
            report.attached += 1
    return report


def add_call_notes(store: Store, owner: User, path: Path) -> MessageReport:
    """Record call notes the owner typed (through E8). Notes are messages on channel 'call'."""
    report = MessageReport()
    actor = Actor("E8", owner)
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            nid = row["note_id"]
            if store.get("message", nid) is not None:
                store.log_refusal(actor, "add_note", "message", nid, "R10", "call note already recorded")
                report.skipped_repeats += 1
                continue
            lease = store.get("lease", row["lease_id"])
            store.write(actor, "message", nid, "Attached", {
                "message_id": nid, "source_export": path.name, "time": row["timestamp"], "sender": "owner",
                "channel": "call", "text": row["text"], "lease_id": row["lease_id"],
                "tenant_id": lease.body.get("tenant_id") if lease else None,
                "language": "en", "case_id": case_for(row["lease_id"], row["timestamp"])})
            report.attached += 1
    return report


def attach_by_hand(store: Store, user: User, message_id: str, lease_id: str) -> None:
    """A person attaches a message from an unknown number to a tenant (E8)."""
    actor = Actor("E8", user)
    rec = store.get("message", message_id)
    if rec is None or rec.status != "Unmatched":
        raise ValueError(f"{message_id} is not an unmatched message")
    lease = store.get("lease", lease_id)
    store.write(actor, "message", message_id, "Attached", dict(
        rec.body, lease_id=lease_id, tenant_id=lease.body.get("tenant_id"), language=lease.body.get("language"),
        case_id=case_for(lease_id, rec.body["time"]), attached_by=user.name))
    q = store.get("queue_item", f"Q-unknown-number-{message_id}")
    if q is not None:
        store.write(actor, "queue_item", q.rid, "Done", q.body)


def thread(store: Store, lease_id: str) -> list:
    """All attached messages for a lease, oldest first (what E6 and the workbench read)."""
    msgs = [m for m in store.all("message", status="Attached") if m.body.get("lease_id") == lease_id]
    msgs += [m for m in store.all("message", status="Extracted") if m.body.get("lease_id") == lease_id]
    return sorted(msgs, key=lambda m: (m.body["time"], m.rid))
