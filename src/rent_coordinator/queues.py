"""E7 Task and Queue Service: the daily follow-up list and the manual queues.

E7 changes no record (Assignment 2, Section 7.2). It reads the store and returns lists:
  - the daily list: each case that needs attention today, listed once, most urgent first,
    with the items waiting on it (candidates to review, open flags, drafts waiting on the owner);
  - the manual queues: unmatched payments, unknown numbers, excess amounts, clarifying questions;
  - the import status (rule R9): date of the latest payment import, marked stale past a limit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

from .store import Store

# Most urgent first. Closed and Due cases are not on the list unless something waits on them.
STATE_ORDER = {"Escalated": 0, "Promise broken": 1, "Late": 2, "Partial": 3, "Promised": 4, "Due": 5}


@dataclass
class ListItem:
    case_id: str
    lease_id: str
    state: str
    balance: float
    days_overdue: int
    why: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    drafts: list[str] = field(default_factory=list)
    follow_up_date: Optional[str] = None


def daily_list(store: Store, as_of: date) -> list[ListItem]:
    pending = {}
    for c in store.all("candidate", status="Candidate"):
        pending.setdefault(c.body.get("case_id"), []).append(c.rid)
    open_flags = {}
    for f in store.all("flag", status="Open"):
        open_flags.setdefault(f.body.get("case_id"), []).append(f.rid)
    waiting_drafts: dict[str, dict[str, list[str]]] = {}      # drafts waiting on the owner (FR-12)
    for d in store.all("draft"):
        if d.status in ("Draft", "Approved"):
            waiting_drafts.setdefault(d.body.get("case_id"), {}).setdefault(d.status, []).append(d.rid)

    items = []
    for case in store.all("case"):
        b = case.body
        due = date.fromisoformat(b["due_date"])
        overdue = max((as_of - date.fromisoformat(b["late_on"])).days, 0)   # counted from the late date
        why = []
        if case.status in ("Escalated", "Promise broken", "Late", "Partial"):
            why.append(case.status)
        follow = b.get("follow_up_date")
        if case.status == "Promised" and follow and date.fromisoformat(follow) <= as_of:
            why.append(f"promise date {follow} reached")
        if pending.get(case.rid):
            why.append(f"{len(pending[case.rid])} candidate(s) to review")
        if open_flags.get(case.rid):
            why.append(f"{len(open_flags[case.rid])} open flag(s)")
        drafts = waiting_drafts.get(case.rid, {})
        if drafts.get("Draft"):
            why.append(f"{len(drafts['Draft'])} draft(s) to approve")
        if drafts.get("Approved"):
            why.append(f"{len(drafts['Approved'])} approved, to send from the company phone")
        if not why:
            continue
        items.append(ListItem(case_id=case.rid, lease_id=b["lease_id"], state=case.status,
                              balance=b["balance"], days_overdue=overdue if due <= as_of else 0, why=why,
                              candidates=pending.get(case.rid, []), flags=open_flags.get(case.rid, []),
                              drafts=drafts.get("Draft", []) + drafts.get("Approved", []), follow_up_date=follow))
    items.sort(key=lambda i: (STATE_ORDER.get(i.state, 9), -i.days_overdue, i.case_id))
    return items


def manual_queues(store: Store) -> dict[str, list[dict]]:
    queues: dict[str, list[dict]] = {}
    for q in store.all("queue_item", status="Open"):
        queues.setdefault(q.body["kind"], []).append({"id": q.rid, **q.body})
    # Tenant texts no extraction has read: GenAI off for the language (C8), the service down
    # (NFR-16), or a reply refused (C7). Derived from message status, so E7 still writes nothing.
    waiting: dict[str, list[str]] = {}
    for m in store.all("message", status="Attached"):
        b = m.body
        if b.get("case_id") and b.get("sender") == "tenant" and b.get("channel") == "text":
            waiting.setdefault(b["case_id"], []).append(m.rid)
    for case_id in sorted(waiting):
        queues.setdefault("texts_to_review", []).append(
            {"id": f"texts-{case_id}", "kind": "texts_to_review", "case_id": case_id, "message_ids": sorted(waiting[case_id])})
    return queues


def import_status(store: Store, as_of: date, stale_after_days: int = 3) -> dict:
    """R9: the date of the latest payment import, and whether it is stale."""
    times = [e["at"] for e in store.audit("payment") if e["outcome"] == "Accepted" and e["actor"] == "E2"]
    if not times:
        return {"latest_import": None, "stale": True}
    latest = max(datetime.fromisoformat(t) for t in times).date()
    return {"latest_import": latest.isoformat(), "stale": (as_of - latest).days > stale_after_days}
