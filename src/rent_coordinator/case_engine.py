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

Owner rules from the stakeholder session of 2026-12-02 (docs/stakeholder-notes.md):
  - A case is late ON its late date, the due date plus the grace days (due the 1st, 3 days of
    grace: late on the 4th). Days overdue count from that date.
  - One broken promise or payment plan raises a flag for the owner, who decides the next step
    (for example a notice). The system never writes the notice.
  - Late fees are calculated and shown ($50 on the late date, then $5 a day until the balance is
    paid) but are not added to the balance; the owner charges or waives them as a decision.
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
    broken_promise_limit: int = 1              # R7: broken promises on one case before a flag (owner: 1)
    days_overdue_threshold: int = 30           # R7: days past the late date before a flag
    late_fee_initial: float = 50.0             # charged on the late date (owner's schedule)
    late_fee_daily: float = 5.0                # each day after the late date until paid in full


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
                    "late_on": p["late_on"].isoformat(), "amount_due": p["amount_due"],
                    "allocations": allocs, "paid": sum(a["amount"] for a in allocs),
                    "balance": p["amount_due"] - sum(a["amount"] for a in allocs), **extra,
                    **self._late_fees(p, allocs, as_of),
                }
                if self._write_if_changed(cid, status, body):
                    changed["cases_written"] += 1
                changed["flags_raised"] += self._escalate(cid, status, body, lease, as_of)
                changed["queue_items"] += self._unclear_promise_actions(cid)
            changed["queue_items"] += self._excess_queue(lease.rid, excess, allocations)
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
                            "late_on": due + timedelta(days=terms["grace_days"]),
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

    def _excess_queue(self, lease_id: str, excess: list, allocations: dict) -> int:
        """R2: an amount beyond all open balances waits in the manual queue. When a later rent period
        opens and absorbs it, the queue item is closed, so the owner is not asked about money that has
        already been applied. (Found by hand: the first version left the item Open.)"""
        n = 0
        now = dict(excess)
        for pay_id, amount in now.items():
            qid = f"Q-excess-{pay_id}"
            q = self.store.get("queue_item", qid)
            if q is None:
                self.store.write(E5, "queue_item", qid, "Open",
                                 {"kind": "excess_payment", "payment_id": pay_id, "amount": amount, "lease_id": lease_id})
                n += 1
            elif q.status == "Open" and q.body["amount"] != amount:
                self.store.write(E5, "queue_item", qid, "Open", dict(q.body, amount=amount))
        for q in self.store.all("queue_item", status="Open"):
            b = q.body
            if b["kind"] == "excess_payment" and b.get("lease_id") == lease_id and b["payment_id"] not in now:
                cases = [cid for cid, allocs in allocations.items() if any(a["payment_id"] == b["payment_id"] for a in allocs)]
                self.store.write(E5, "queue_item", q.rid, "Done", dict(b, carried_to=cases[1:], amount_left=0))
        return n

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

    STATE_DECISIONS = ("grace", "payment plan", "close")

    def _decided_after_escalation(self, cid: str, decision: dict) -> bool:
        """Was the owner's decision recorded after the case's latest escalation? Ordered by the audit
        log, not by timestamps, which can be equal (a fixed clock, or two actions in the same second)."""
        esc = [e["event_id"] for e in self.store.audit("case", cid)
               if e["outcome"] == "Accepted" and '"status": "Escalated"' in (e["new"] or "")
               and '"status": "Escalated"' not in (e["prior"] or "")]
        dec = [e["event_id"] for e in self.store.audit("decision", decision["_rid"]) if e["outcome"] == "Accepted"]
        return bool(dec) and (not esc or dec[0] > esc[-1])

    def _owner_decision(self, cid: str) -> Optional[dict]:
        """The owner's latest decision that changes a case's state. Fee and note decisions do not."""
        decisions = [dict(d.body, _rid=d.rid) for d in self.store.all("decision", status="Recorded")
                     if d.body.get("case_id") == cid and d.body.get("type") in self.STATE_DECISIONS]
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
                state = "Partial" if as_of >= p["late_on"] else "Due"        # promise kept, balance remains
                extra["promise_status"] = "kept"
            elif as_of > _d(promise["date"]):
                state = "Promise broken"
                extra["promise_status"] = "broken"
            else:
                state = "Promised"
                extra["promise_status"] = "pending"
        elif as_of >= p["late_on"]:
            state = "Partial" if paid > 0 else "Late"
        else:
            state = "Due"

        # An escalated case stays escalated until the owner decides; it keeps its promise details
        # (an earlier version returned early here and dropped the follow-up date).
        current = self.store.get("case", p["case_id"])
        if current is not None and current.status == "Escalated":
            # Escalated -> Promised only when the owner records grace or a plan AFTER the escalation.
            # (An older decision would otherwise release a case that a broken plan just escalated.)
            decided_after = decision is not None and self._decided_after_escalation(p["case_id"], decision)
            if not (decided_after and promise):
                return "Escalated", {**extra, "escalation_reasons": current.body.get("escalation_reasons", [])}
        return state, extra

    def _write_if_changed(self, cid: str, status: str, body: dict) -> bool:
        current = self.store.get("case", cid)
        if current is not None:
            keep = {k: current.body[k] for k in ("escalation_reasons", "broken_promises", "escalated_at") if k in current.body}
            body = {**keep, **body}
        # R7 counts broken promises, not the times the case was seen in that state: record each
        # broken promise once, by its source. (An earlier version counted transitions, so moving the
        # run date back and forth counted the same promise twice and escalated the case.)
        # Recorded even while the case is Escalated, so a promise broken during escalation still counts.
        if body.get("promise_status") == "broken":
            source = body["active_promise"]["source"]
            if source not in body.get("broken_promises", []):
                body["broken_promises"] = body.get("broken_promises", []) + [source]
        if current is not None and current.status == status and current.body == body:
            return False
        self.store.write(E5, "case", cid, status, body)
        return True

    # ------------------------------------------------------------- R7
    def _escalate(self, cid: str, status: str, body: dict, lease, as_of: date) -> int:
        """R7: raise a flag, in plain words, for each condition the owner must decide on."""
        if status in ("Closed", "Escalated"):
            return 0
        reasons = []                                   # (flag code, source links, message)
        current = self.store.get("case", cid)
        broken = current.body.get("broken_promises", []) if current else []
        if len(broken) >= self.settings.broken_promise_limit:
            promise = body.get("active_promise") or {}
            for source in broken:                      # one flag per broken promise or plan
                what = "Payment plan" if source.startswith("decision:") else "Promise"
                msg = (f"{what} of ${promise.get('amount', 0):,.0f} for {promise.get('date', '?')} not kept. "
                       "Owner decides the next step.") if source == promise.get("source") else \
                      f"{what} ({source}) not kept. Owner decides the next step."
                reasons.append((f"broken-{source}", [source], msg))
        days = (as_of - _d(body["late_on"])).days
        if days >= self.settings.days_overdue_threshold:
            reasons.append(("days_overdue", [cid],
                            f"{days} days past the late date ({body['late_on']}); limit {self.settings.days_overdue_threshold}."))
        if lease.status == "Ended":
            reasons.append(("ended_with_balance", [lease.rid, cid],
                            f"Lease {lease.rid} has ended with ${body['balance']:,.0f} unpaid."))
        for c in self.store.all("candidate"):
            if c.body.get("case_id") == cid and c.status in ACCEPTED and c.body.get("type") == "sensitive mention":
                reasons.append((f"sensitive-{c.rid}", c.body.get("message_ids", [c.rid]),
                                f"Tenant mentioned: {c.body.get('note') or 'a dispute, repair, hardship or legal matter'}."))
        # Once the owner has decided on the case, a condition that was already flagged does
        # not escalate it again; only a new reason does (C4, retained human authority).
        if self._owner_decision(cid) is not None:
            reasons = [r for r in reasons if self.store.get("flag", f"F-{cid}-{r[0]}") is None]
        if not reasons:
            return 0
        raised = 0
        for code, links, msg in reasons:
            fid = f"F-{cid}-{code}"
            if self.store.get("flag", fid) is None:
                self.store.write(E5, "flag", fid, "Open",
                                 {"case_id": cid, "reason": code.split("-")[0], "message": msg, "source_links": links})
                raised += 1
        self.store.write(E5, "case", cid, "Escalated",
                         dict(current.body, escalation_reasons=[m for _, _, m in reasons],
                              escalated_at=self.store.clock().isoformat(timespec="seconds")))
        return raised

    # ------------------------------------------------------------- late fees (owner schedule)
    def _late_fees(self, p: dict, allocs: list[dict], as_of: date) -> dict:
        """Fees accrued under the owner's schedule, shown beside the balance, never added to it.
        They start on the late date and stop on the day the period is paid in full."""
        if as_of < p["late_on"]:
            return {"late_fees_accrued": 0.0}
        stop, paid = as_of, 0.0
        for a in sorted(allocs, key=lambda a: a["date"]):
            paid += a["amount"]
            if paid >= p["amount_due"]:
                stop = min(as_of, _d(a["date"]))
                break
        if stop < p["late_on"]:
            return {"late_fees_accrued": 0.0}       # paid in full before it was late
        days = (stop - p["late_on"]).days
        return {"late_fees_accrued": self.settings.late_fee_initial + self.settings.late_fee_daily * days,
                "late_fee_days": days}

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
