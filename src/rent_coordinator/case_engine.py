"""E5 Case Engine: applies the processing rules. Uses no GenAI.

A case is one rent period under one lease. Only this element writes cases (C1).
It reads only Confirmed or Corrected items and makes no decision the owner holds.

Design choice: each run recomputes every allocation and state from the stored payments,
promises and decisions, then writes only the cases that changed. Recomputing (instead of
applying each event incrementally) is what makes rule R3 simple: a reversed payment is no
longer Matched, so it drops out of the next allocation and a case it had closed reopens.
It also makes the engine idempotent: running it twice on the same date changes nothing.

Rules implemented here: R1 case opening, R2 allocation, R3 reversal, R4 promise
activation, R5 promise check, R6 unclear promise, and the R7 escalation conditions that
need no conflict detection. R7 conflicts and R8 draft withdrawal come with build step B8.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from .rent_roll import confirmed_terms
from .store import Actor, Store

E5 = Actor("E5")
ACCEPTED = ("Confirmed", "Corrected")


@dataclass
class Settings:
    """Limits the owner chooses (Assignment 2: R2, R7 and R9 limits are owner settings)."""
    tracking_start: date = date(2026, 11, 1)   # first rent period the system tracks (go-live)
    broken_promise_limit: int = 2              # R7: broken promises on one lease before a flag
    days_overdue_threshold: int = 30           # R7: days past due before a flag


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _month_iter(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _due_date(y: int, m: int, due_day: int) -> date:
    return date(y, m, min(due_day, calendar.monthrange(y, m)[1]))


def case_id(lease_id: str, y: int, m: int) -> str:
    return f"C-{lease_id}-{y:04d}-{m:02d}"


class CaseEngine:
    def __init__(self, store: Store, settings: Optional[Settings] = None):
        self.store = store
        self.settings = settings or Settings()

    # ------------------------------------------------------------------
    def run(self, as_of: date) -> dict:
        """Apply the rules as of a date. Returns counts of what changed."""
        changed = {"cases_written": 0, "flags_raised": 0, "queue_items": 0, "superseded": 0}
        for lease in self.store.all("lease"):
            terms = confirmed_terms(self.store, lease.rid)
            if terms is None:
                continue  # R1: no case until every term is Confirmed or Corrected
            periods = self._periods(lease, terms, as_of)
            if not periods and lease.status == "Current":
                continue
            payments = self._payments(lease.rid, as_of)
            allocations, excess = self._allocate(periods, payments)
            changed["superseded"] += self._supersede_promises(periods)
            for p in periods:
                cid = p["case_id"]
                allocs = allocations[cid]
                status, extra = self._state(p, allocs, as_of, lease)
                body = {
                    "lease_id": lease.rid, "period": p["period"], "due_date": p["due"].isoformat(),
                    "late_after": p["late_after"].isoformat(), "amount_due": p["amount_due"],
                    "allocations": allocs, "paid": sum(a["amount"] for a in allocs),
                    "balance": p["amount_due"] - sum(a["amount"] for a in allocs), **extra,
                }
                if self._write_if_changed(cid, status, body):
                    changed["cases_written"] += 1
                changed["flags_raised"] += self._escalate(cid, status, body, lease, as_of)
                changed["queue_items"] += self._unclear_promise_actions(cid)
            for pay_id, amount in excess:
                qid = f"Q-excess-{pay_id}"
                if self.store.get("queue_item", qid) is None:
                    self.store.write(E5, "queue_item", qid, "Open",
                                     {"kind": "excess_payment", "payment_id": pay_id, "amount": amount,
                                      "lease_id": lease.rid})
                    changed["queue_items"] += 1
        return changed

    # ------------------------------------------------------------- R1
    def _periods(self, lease, terms: dict, as_of: date) -> list[dict]:
        """Rent periods whose due date has arrived, inside the lease and the tracking window."""
        start = max(_d(terms["start_date"]), self.settings.tracking_start)
        end = min(_d(terms["end_date"]), as_of)
        periods = []
        for y, m in _month_iter(start, end):
            due = _due_date(y, m, terms["due_day"])
            if due < start or due > end:
                continue
            if lease.status == "Ended" and self.store.get("case", case_id(lease.rid, y, m)) is None:
                continue  # R1: no new period once the lease is Ended
            periods.append({"case_id": case_id(lease.rid, y, m), "period": f"{y:04d}-{m:02d}", "due": due,
                            "late_after": due + timedelta(days=terms["grace_days"]),
                            "amount_due": terms["rent"]})
        return periods

    # ------------------------------------------------------------- R2, R3
    def _payments(self, lease_id: str, as_of: date) -> list[dict]:
        """Matched payments for the lease received by the run date. Reversed ones are excluded (R3)."""
        pays = [p.body for p in self.store.all("payment", status="Matched")
                if p.body.get("lease_id") == lease_id and _d(p.body["date"]) <= as_of]
        return sorted(pays, key=lambda b: (b["date"], b["payment_id"]))

    @staticmethod
    def _allocate(periods: list[dict], payments: list[dict]):
        """R2: each payment goes to the oldest open period first; the remainder carries forward.
        An amount beyond all open balances goes to the manual queue."""
        owed = {p["case_id"]: p["amount_due"] for p in periods}
        order = [p["case_id"] for p in periods]  # periods are oldest first
        allocations: dict[str, list[dict]] = {cid: [] for cid in order}
        excess = []
        for pay in payments:
            remaining = pay["amount"]
            for cid in order:
                if remaining <= 0:
                    break
                take = min(remaining, owed[cid])
                if take > 0:
                    allocations[cid].append({"payment_id": pay["payment_id"], "amount": take, "date": pay["date"]})
                    owed[cid] -= take
                    remaining -= take
            if remaining > 0:
                excess.append((pay["payment_id"], remaining))
        return allocations, excess

    # ------------------------------------------------------------- R4
    def _promises(self, cid: str) -> list:
        return [c for c in self.store.all("candidate")
                if c.body.get("case_id") == cid and c.status in ACCEPTED and c.body.get("type") == "firm promise"
                and c.body.get("amount") and c.body.get("date")]

    def _supersede_promises(self, periods: list[dict]) -> int:
        """R4: a newer confirmed firm promise becomes active; earlier ones are marked Superseded."""
        n = 0
        for p in periods:
            promises = sorted(self._promises(p["case_id"]), key=lambda c: (c.body.get("made_on", ""), c.rid))
            for older in promises[:-1]:
                self.store.write(E5, "candidate", older.rid, "Superseded", older.body)
                n += 1
        return n

    def _owner_decision(self, cid: str) -> Optional[dict]:
        decisions = [d.body for d in self.store.all("decision", status="Recorded") if d.body.get("case_id") == cid]
        return sorted(decisions, key=lambda b: b.get("time", ""))[-1] if decisions else None

    # ------------------------------------------------------------- states
    def _state(self, p: dict, allocs: list[dict], as_of: date, lease) -> tuple[str, dict]:
        paid = sum(a["amount"] for a in allocs)
        balance = p["amount_due"] - paid
        extra: dict = {}
        if balance <= 0:
            return "Closed", extra                                   # any open state -> Closed at zero
        decision = self._owner_decision(p["case_id"])
        if decision and decision.get("type") == "close":
            return "Closed", {"closed_by_decision": True}            # Escalated -> Closed by the owner
        promise = None
        if decision and decision.get("type") in ("grace", "payment plan") and decision.get("date"):
            promise = {"amount": decision.get("amount", balance), "date": decision["date"],
                       "made_on": decision.get("time", "")[:10], "source": f"decision:{decision.get('time', '')}"}
        active = self._promises(p["case_id"])
        if active and promise is None:
            c = sorted(active, key=lambda c: (c.body.get("made_on", ""), c.rid))[-1]
            promise = {"amount": c.body["amount"], "date": c.body["date"], "made_on": c.body.get("made_on", ""),
                       "source": c.rid}
        # Work out the state the rules give, keeping the promise details either way.
        if promise is not None:
            # R5: compare what was allocated since the promise with what was promised.
            since = sum(a["amount"] for a in allocs if a["date"] >= (promise["made_on"] or "0000"))
            extra = {"active_promise": promise, "paid_since_promise": since,
                     "still_expected": max(promise["amount"] - since, 0), "follow_up_date": promise["date"]}
            if since >= promise["amount"]:
                state = "Partial" if as_of > p["late_after"] else "Due"       # promise kept, balance remains
            elif as_of > _d(promise["date"]):
                state = "Promise broken"
            else:
                state = "Promised"
        elif as_of > p["late_after"]:
            state = "Partial" if paid > 0 else "Late"
        else:
            state = "Due"

        # An escalated case stays escalated until the owner decides; it keeps its promise details
        # (an earlier version returned early here and dropped the follow-up date).
        current = self.store.get("case", p["case_id"])
        if current is not None and current.status == "Escalated" and not (decision and promise):
            return "Escalated", {**extra, "escalation_reasons": current.body.get("escalation_reasons", [])}
        return state, extra

    def _write_if_changed(self, cid: str, status: str, body: dict) -> bool:
        current = self.store.get("case", cid)
        if current is not None:
            keep = {k: current.body[k] for k in ("escalation_reasons", "broken_promises") if k in current.body}
            body = {**keep, **body}
        # R7 counts broken promises, not the times the case was seen in that state: record each
        # broken promise once, by its source. (An earlier version counted transitions, so moving the
        # run date back and forth counted the same promise twice and escalated the case.)
        if status == "Promise broken":
            source = body["active_promise"]["source"]
            if source not in body.get("broken_promises", []):
                body["broken_promises"] = body.get("broken_promises", []) + [source]
        if current is not None and current.status == status and current.body == body:
            return False
        self.store.write(E5, "case", cid, status, body)
        return True

    # ------------------------------------------------------------- R7
    def _escalate(self, cid: str, status: str, body: dict, lease, as_of: date) -> int:
        if status in ("Closed", "Escalated"):
            return 0
        reasons = []
        current = self.store.get("case", cid)
        broken = len(current.body.get("broken_promises", [])) if current else 0
        if broken >= self.settings.broken_promise_limit:
            reasons.append(("broken_promises", [cid]))
        if (as_of - _d(body["due_date"])).days >= self.settings.days_overdue_threshold:
            reasons.append(("days_overdue", [cid]))
        if lease.status == "Ended":
            reasons.append(("ended_with_balance", [lease.rid, cid]))
        for c in self.store.all("candidate"):
            if c.body.get("case_id") == cid and c.status in ACCEPTED and c.body.get("type") == "sensitive mention":
                reasons.append(("sensitive_mention", c.body.get("message_ids", [c.rid])))
        # Once the owner has decided on the case, a condition that was already flagged does
        # not escalate it again; only a new reason does. Otherwise the engine would overrule
        # the owner's decision on its next run (C4, retained human authority).
        if self._owner_decision(cid) is not None:
            reasons = [(code, links) for code, links in reasons
                       if self.store.get("flag", f"F-{cid}-{code}") is None]
        if not reasons:
            return 0
        raised = 0
        for code, links in reasons:
            fid = f"F-{cid}-{code}"
            if self.store.get("flag", fid) is None:
                self.store.write(E5, "flag", fid, "Open", {"case_id": cid, "reason": code, "source_links": links})
                raised += 1
        self.store.write(E5, "case", cid, "Escalated", dict(current.body, escalation_reasons=[r for r, _ in reasons]))
        return raised

    # ------------------------------------------------------------- R6
    def _unclear_promise_actions(self, cid: str) -> int:
        n = 0
        for c in self.store.all("candidate"):
            if c.body.get("case_id") == cid and c.status in ACCEPTED and c.body.get("type") == "unclear promise":
                qid = f"Q-clarify-{c.rid}"
                if self.store.get("queue_item", qid) is None:
                    self.store.write(E5, "queue_item", qid, "Open",
                                     {"kind": "clarifying_question", "case_id": cid, "candidate_id": c.rid})
                    n += 1
        return n
