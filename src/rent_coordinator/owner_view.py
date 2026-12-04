"""Owner view: John's day at a glance (a second, owner-only view of E8; CH-33).

The staff workbench lists every case and every queue. The owner needs less: where the month
stands, what only he can do today, and how much the staff is handling. This module reads the
store and returns that summary. Like E7 it changes no record; the owner's actions (approve,
mark sent, resolve a flag) go through rent_coordinator.workbench, so every rule and role check
is the same one the workbench uses.

Only the owner texts tenants (C5). Drafts appear here and nowhere in the staff counts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from .queues import import_status, manual_queues
from .store import Store

# Order of the "Decide" list: a story that disagrees with the records first.
FLAG_ORDER = {"conflict": 0, "sensitive": 1, "ended_with_balance": 2, "days_overdue": 3}


@dataclass
class CaseLine:
    case_id: str
    lease_id: str
    balance: float
    items: list[dict] = field(default_factory=list)      # flags or drafts, newest first


@dataclass
class OwnerDay:
    as_of: date
    period: str
    due: float
    collected: float
    outstanding: float
    tenants_owing: int
    status_counts: dict[str, int]
    decide: list[CaseLine]                 # open flags other than broken promises
    broken_promises: list[CaseLine]        # open broken-promise flags
    promises_today: list[dict]             # promises whose date is today
    to_approve: list[dict]                 # drafts waiting on the owner
    to_send: list[dict]                    # approved, for the owner to send from the company phone
    staff: dict[str, int]                  # counts only: work the staff is doing
    latest_import: Optional[str] = None
    import_stale: bool = True

    @property
    def needs_owner(self) -> int:
        return len(self.decide) + len(self.broken_promises) + len(self.to_approve) + len(self.to_send)


def _case_lines(store: Store, flags: list) -> list[CaseLine]:
    lines: dict[str, CaseLine] = {}
    for f in flags:
        cid = f.body["case_id"]
        if cid not in lines:
            case = store.get("case", cid)
            lines[cid] = CaseLine(cid, case.body["lease_id"], case.body["balance"])
        lines[cid].items.append({"flag_id": f.rid, "reason": f.body["reason"], "message": f.body.get("message", "")})
    out = list(lines.values())
    out.sort(key=lambda l: (min(FLAG_ORDER.get(i["reason"], 9) for i in l.items), l.case_id))
    return out


def owner_day(store: Store, as_of: date) -> OwnerDay:
    period = f"{as_of.year:04d}-{as_of.month:02d}"
    cases = [c for c in store.all("case") if c.body.get("period") == period]
    due = sum(c.body["amount_due"] for c in cases)
    outstanding = sum(max(c.body["balance"], 0) for c in cases)
    counts: dict[str, int] = {}
    for c in cases:
        counts[c.status] = counts.get(c.status, 0) + 1

    open_flags = store.all("flag", status="Open")
    broken = [f for f in open_flags if f.body.get("reason") == "broken"]
    others = [f for f in open_flags if f.body.get("reason") != "broken"]

    promises_today = []
    for c in store.all("case", status="Promised"):
        if c.body.get("follow_up_date") == as_of.isoformat():
            promises_today.append({"case_id": c.rid, "lease_id": c.body["lease_id"], "balance": c.body["balance"]})

    def draft_row(d):
        b = d.body
        return {"draft_id": d.rid, "case_id": b["case_id"], "lease_id": b.get("lease_id"), "kind": b.get("kind"),
                "language": b.get("language"), "text": b.get("text", ""), "english": b.get("translation") or b.get("text", ""),
                "balance": b.get("cited_balance")}

    to_approve = sorted((draft_row(d) for d in store.all("draft", status="Draft")), key=lambda r: r["case_id"])
    to_send = sorted((draft_row(d) for d in store.all("draft", status="Approved")), key=lambda r: r["case_id"])

    staff = {kind: len(items) for kind, items in manual_queues(store).items()}
    staff["candidates_to_review"] = len(store.all("candidate", status="Candidate"))
    imp = import_status(store, as_of)
    return OwnerDay(as_of=as_of, period=period, due=due, collected=due - outstanding, outstanding=outstanding,
                    tenants_owing=sum(1 for c in cases if c.body["balance"] > 0), status_counts=counts,
                    decide=_case_lines(store, others), broken_promises=_case_lines(store, broken),
                    promises_today=promises_today, to_approve=to_approve, to_send=to_send, staff=staff,
                    latest_import=imp["latest_import"], import_stale=imp["stale"])
