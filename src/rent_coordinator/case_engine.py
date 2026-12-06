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
need no conflict detection. R7 conflicts (FR-13) and R8 draft withdrawal were added in build step B8.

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

from .drafting import needed_draft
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
        changed = {"cases_written": 0, "flags_raised": 0, "queue_items": 0, "superseded": 0, "drafts_withdrawn": 0}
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
                changed["drafts_withdrawn"] += self._withdraw_drafts(cid, as_of)     # last: sees the new queue items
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
            # No amount given (the form sends none) means the whole balance; .get("amount", balance)
            # returned None when the key was there but empty, and the run crashed (V-32).
            promise = {"amount": decision.get("amount") or balance, "date": decision["date"],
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
        if status == "Closed":
            return 0
        conflicts = self._conflicts(cid, body, lease, as_of)
        current = self.store.get("case", cid)
        broken = self._broken_reasons(current, body)
        if status == "Escalated":
            # Already with the owner: a new conflict (FR-13) or a promise broken since is still
            # flagged; the case is not rewritten. (Found Dec 5: a promise confirmed after a conflict
            # escalated the case was never flagged, so the order of clicks changed the owner's page.)
            return self._raise_flags(cid, [r for r in conflicts + broken
                                           if self.store.get("flag", f"F-{cid}-{r[0]}") is None])
        reasons = list(broken)                         # (flag code, source links, message, facts)
        days = (as_of - _d(body["late_on"])).days
        if days >= self.settings.days_overdue_threshold:
            reasons.append(("days_overdue", [cid],
                            f"{days} days past the late date ({body['late_on']}); limit {self.settings.days_overdue_threshold}.",
                            {"days": days}))
        if lease.status == "Ended":
            reasons.append(("ended_with_balance", [lease.rid, cid],
                            f"Lease {lease.rid} has ended with ${body['balance']:,.0f} unpaid.",
                            {"balance": body["balance"]}))
        for c in self.store.all("candidate"):
            if c.body.get("case_id") == cid and c.status in ACCEPTED and c.body.get("type") == "sensitive mention":
                reasons.append((f"sensitive-{c.rid}", c.body.get("message_ids", [c.rid]),
                                f"Tenant mentioned: {c.body.get('note') or 'a dispute, repair, hardship or legal matter'}.",
                                {"note": c.body.get("note")}))
        reasons += conflicts                           # R7: an open conflict escalates the case
        # Once the owner has decided on the case, a condition that was already flagged does
        # not escalate it again; only a new reason does (C4, retained human authority).
        if self._owner_decision(cid) is not None:
            reasons = [r for r in reasons if self.store.get("flag", f"F-{cid}-{r[0]}") is None]
        if not reasons:
            return 0
        raised = self._raise_flags(cid, reasons)
        self.store.write(E5, "case", cid, "Escalated",
                         dict(current.body, escalation_reasons=[r[2] for r in reasons],
                              escalated_at=self.store.clock().isoformat(timespec="seconds")))
        return raised

    def _broken_reasons(self, current, body: dict) -> list:
        """R7: one flag reason per broken promise or plan, once the limit is reached."""
        broken = current.body.get("broken_promises", []) if current else []
        if len(broken) < self.settings.broken_promise_limit:
            return []
        reasons = []
        promise = body.get("active_promise") or {}
        for source in broken:
            what = "Payment plan" if source.startswith("decision:") else "Promise"
            facts = {"what": "plan" if what == "Payment plan" else "promise"}
            if source == promise.get("source"):
                msg = (f"{what} of ${promise.get('amount', 0):,.0f} for {promise.get('date', '?')} not kept. "
                       "Owner decides the next step.")
                facts.update(amount=promise.get("amount"), date=promise.get("date"))
            else:
                msg = f"{what} ({source}) not kept. Owner decides the next step."
            reasons.append((f"broken-{source}", [source], msg, facts))
        return reasons

    def _raise_flags(self, cid: str, reasons: list) -> int:
        raised = 0
        for code, links, msg, facts in reasons:
            fid = f"F-{cid}-{code}"
            if self.store.get("flag", fid) is None:
                # facts: the figures behind the message, so the owner view can say it in plain words
                self.store.write(E5, "flag", fid, "Open",
                                 {"case_id": cid, "reason": code.split("-")[0], "message": msg, "source_links": links,
                                  "facts": facts})
                raised += 1
        return raised

    # ------------------------------------------------------------- R7 conflicts (FR-13)
    CLAIM_WINDOW_BEFORE_DUE = 10     # days before the due date a payment still counts for the period
    CLAIM_WINDOW_AFTER = 3           # days after the claim a bank export may lag

    def _conflicts(self, cid: str, body: dict, lease, as_of: date) -> list:
        """A confirmed claim the records do not bear out. Raises a flag and changes no value:
        not the balance, not the rent roll. The owner records which applies."""
        out = []
        for c in self.store.all("candidate"):
            cb = c.body
            if cb.get("case_id") != cid or c.status not in ACCEPTED:
                continue
            links = list(cb.get("message_ids") or []) + [c.rid]
            if cb.get("type") == "payment claim":
                found = self._payment_claim_conflict(cb, body, lease, as_of)
                if found:
                    out.append((f"conflict-{c.rid}", links, *found))
            elif cb.get("type") == "arrangement claim":
                terms = confirmed_terms(self.store, lease.rid) or {}
                said = cb.get("note") or cb.get("evidence") or "a different arrangement"
                out.append((f"conflict-{c.rid}", links,
                            f"Tenant says: {said}. Lease on file: ${terms.get('rent', 0):,.0f} due on day "
                            f"{terms.get('due_day', '?')}, {terms.get('grace_days', '?')} days' grace. "
                            "Nothing was changed. Owner records which applies.",
                            {"claim": "arrangement", "said": said, "rent": terms.get("rent"),
                             "due_day": terms.get("due_day")}))
        return out

    def _payment_claim_conflict(self, claim: dict, body: dict, lease, as_of: date) -> Optional[tuple]:
        """(message, facts) when the records disagree with a payment claim, else None."""
        made_on = _d(claim.get("made_on") or as_of.isoformat())
        start = _d(body["due_date"]) - timedelta(days=self.CLAIM_WINDOW_BEFORE_DUE)
        end = min(made_on + timedelta(days=self.CLAIM_WINDOW_AFTER), as_of)
        pays = [p.body for p in self.store.all("payment", status="Matched")
                if p.body.get("lease_id") == lease.rid and start <= _d(p.body["date"]) <= end]
        total = sum(p["amount"] for p in pays)
        claimed = claim.get("amount")
        if claimed:
            if any(abs(p["amount"] - claimed) <= 1 for p in pays) or (pays and abs(total - claimed) <= 1):
                return None
            said = f"Tenant says they paid ${claimed:,.0f} (message of {made_on})"
        else:
            if pays:
                return None                  # the claim names no amount and a payment is on record
            said = f"Tenant says they paid (message of {made_on})"
        msg = f"{said}; the records show ${total:,.0f} from this tenant between {start} and {end}."
        facts = {"claim": "payment", "claimed": claimed, "made_on": made_on.isoformat(), "records": total}
        held = [p.body for p in self.store.all("payment", status="Unmatched")
                if start <= _d(p.body["date"]) <= end and (not claimed or abs(p.body["amount"] - claimed) <= 1)]
        if held:
            msg += f" {len(held)} unmatched payment(s) in the queue could be theirs."
            facts["unmatched"] = len(held)
        imports = [e["at"][:10] for e in self.store.audit("payment") if e["outcome"] == "Accepted" and e["actor"] == "E2"]
        if imports and max(imports) < made_on.isoformat():
            msg += f" The latest payment import is from {max(imports)}, before the claim."
        return msg + " Nothing was changed. Owner records which applies.", facts

    # ------------------------------------------------------------- R8
    def _withdraw_drafts(self, cid: str, as_of: date) -> int:
        """R8: withdraw a Draft or Approved message when a payment changes the balance it cites,
        a conflict flag opens on its case, or the case is escalated. Also when the case now needs a
        different message, for example after the tenant replied with a promise (CH-32).
        A Sent message is history."""
        case = self.store.get("case", cid)
        if case is None:
            return 0
        conflict = any(f.body.get("case_id") == cid and f.body.get("reason") == "conflict"
                       for f in self.store.all("flag", status="Open"))
        n = 0
        for d in self.store.all("draft"):
            if d.body.get("case_id") != cid or d.status not in ("Draft", "Approved"):
                continue
            if case.status == "Escalated":
                why = "case escalated"
            elif conflict:
                why = "conflict open on the case"
            elif case.body.get("balance") != d.body.get("cited_balance"):
                why = f"balance changed from {d.body.get('cited_balance')} to {case.body.get('balance')}"
            elif (needed_draft(self.store, case, as_of) or (None,))[0] != d.body.get("kind"):
                need = (needed_draft(self.store, case, as_of) or (None,))[0]
                why = (f"replaced: the case now needs a {need.replace('_', ' ')}" if need
                       else f"case is now {case.status}; no message is due yet")
            else:
                continue
            self.store.write(E5, "draft", d.rid, "Withdrawn", dict(d.body, withdrawn_reason=why,
                             withdrawn_at=self.store.clock().isoformat(timespec="seconds")))
            n += 1
        return n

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
