"""E8 Review Workbench: the actions a reviewer and the owner take.

This module is the workbench's logic; app/workbench_app.py is only the screen on top of it.
Keeping them apart lets every rule here be tested without a browser.

E8 checks the user's role before every write (Assignment 2, Section 7.2). The store checks
again (controls C3 and C4), so a mistake in either layer is still caught by the other. A refused
attempt is logged in the audit record (NFR-02). E8 shows no recommendation and has no send
function: the owner sends an approved message from the company phone himself (C5).
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from .drafting import stale_reason
from .store import Actor, Store, User

CANDIDATE_TYPES = ("firm promise", "unclear promise", "reason note", "payment claim",
                   "arrangement claim", "sensitive mention")
DECISION_TYPES = ("grace", "payment plan", "close", "charge late fee", "waive late fee",
                  "notice served", "refer to attorney", "note")


class NotAllowed(PermissionError):
    pass


class StaleDraft(ValueError):
    pass


def _owner_only(store: Store, user: User, action: str, rtype: str, rid: str) -> None:
    if user.role != "owner":
        store.log_refusal(Actor("E8", user), action, rtype, rid, "C4", f"{action} requires the owner role")
        raise NotAllowed(f"{action} requires the owner role")


# ------------------------------------------------------------- reviewer and owner

def review_candidate(store: Store, user: User, candidate_id: str, action: str,
                     changes: Optional[dict] = None, note: str = "") -> None:
    """Confirm, correct or reject a candidate (FR-09). A correction keeps the prior value (C3)."""
    rec = store.get("candidate", candidate_id)
    if rec is None or rec.status != "Candidate":
        raise ValueError(f"{candidate_id} is not waiting for review")
    status = {"confirm": "Confirmed", "correct": "Corrected", "reject": "Rejected"}[action]
    body = dict(rec.body)
    if action == "correct":
        if not changes:
            raise ValueError("a correction needs at least one changed field")
        body.update(changes)
    body.update(reviewed_by=user.name, review_note=note)
    store.write(Actor("E8", user), "candidate", candidate_id, status, body)


def enter_candidate(store: Store, user: User, case_id: str, ctype: str, message_ids: list[str],
                    amount: Optional[float] = None, when: Optional[str] = None, note: str = "",
                    source: str = "manual") -> str:
    """Enter a candidate by hand, for example while the GenAI service is down (NFR-16).

    A person entering it is also confirming it, so it is stored as Confirmed with that person attached.
    It still needs the message it comes from (C6).
    """
    if ctype not in CANDIDATE_TYPES:
        raise ValueError(f"unknown candidate type {ctype!r}")
    n = len([c for c in store.all("candidate") if c.rid.startswith(f"K-{case_id}-M")]) + 1
    cid = f"K-{case_id}-M{n}"
    store.write(Actor("E8", user), "candidate", cid, "Confirmed", {
        "case_id": case_id, "type": ctype, "amount": amount, "date": when, "message_ids": message_ids,
        "made_on": _message_date(store, message_ids), "note": note, "entered_by": user.name, "source": source})
    return cid


def _message_date(store: Store, message_ids: list[str]) -> str:
    days = [store.get("message", m).body["time"][:10] for m in message_ids if store.get("message", m)]
    return min(days) if days else ""


# ------------------------------------------------------------- owner only (C4)

def record_decision(store: Store, user: User, case_id: str, dtype: str, note: str = "",
                    amount: Optional[float] = None, when: Optional[str] = None) -> str:
    """The owner decides on a case (FR-15): grace, a payment plan, closing it, and so on."""
    did = f"D-{case_id}-{len(store.all('decision')) + 1}"
    _owner_only(store, user, "record_decision", "decision", did)
    if dtype not in DECISION_TYPES:
        raise ValueError(f"unknown decision type {dtype!r}")
    if dtype in ("grace", "payment plan") and not when:
        raise ValueError("grace and payment plans need a date")
    store.write(Actor("E8", user), "decision", did, "Recorded", {
        "case_id": case_id, "type": dtype, "note": note, "amount": amount, "date": when,
        "user": user.name, "time": store.clock().isoformat(timespec="seconds")})
    return did


def resolve_flag(store: Store, user: User, flag_id: str, note: str) -> None:
    _owner_only(store, user, "resolve_flag", "flag", flag_id)
    rec = store.get("flag", flag_id)
    store.write(Actor("E8", user), "flag", flag_id, "Resolved", dict(rec.body, resolution=note, resolved_by=user.name))


def approve_draft(store: Store, user: User, draft_id: str, edited_text: Optional[str] = None) -> None:
    """The owner approves a draft, optionally editing it; an edit is recorded (C9)."""
    _owner_only(store, user, "approve_draft", "draft", draft_id)
    rec = store.get("draft", draft_id)
    if rec is None or rec.status != "Draft":
        raise ValueError(f"{draft_id} is not a draft waiting for approval")
    stale = stale_reason(store, rec)
    if stale:                                       # R8: a stale draft cannot be approved
        store.log_refusal(Actor("E8", user), "approve_draft", "draft", draft_id, "R8", f"stale draft: {stale}")
        raise StaleDraft(f"{draft_id} can no longer be approved: {stale}. Run the Case Engine for a new draft.")
    body = dict(rec.body, approved_by=user.name)
    if edited_text is not None and edited_text != rec.body.get("text"):
        body.update(text=edited_text, original_text=rec.body.get("text"), edited=True)
    store.write(Actor("E8", user), "draft", draft_id, "Approved", body)


def mark_sent(store: Store, user: User, draft_id: str) -> None:
    """The owner sent the approved text from the company phone himself and records that (C5)."""
    _owner_only(store, user, "mark_sent", "draft", draft_id)
    rec = store.get("draft", draft_id)
    if rec is None or rec.status != "Approved":
        raise ValueError(f"{draft_id} has not been approved")
    store.write(Actor("E8", user), "draft", draft_id, "Sent", dict(rec.body, sent_by=user.name))
    if rec.body.get("kind") == "clarifying_question":       # the question has been asked (R6)
        for q in store.all("queue_item", status="Open"):
            if q.body.get("kind") == "clarifying_question" and q.body.get("candidate_id") == rec.body.get("key"):
                store.write(Actor("E8", user), "queue_item", q.rid, "Done", dict(q.body, answered_by_draft=draft_id))


def end_lease(store: Store, user: User, lease_id: str) -> None:
    _owner_only(store, user, "end_lease", "lease", lease_id)
    rec = store.get("lease", lease_id)
    store.write(Actor("E8", user), "lease", lease_id, "Ended", rec.body)


def case_history(store: Store, case_id: str) -> list[dict]:
    """Every audit event about the case and the items attached to it (flow 15)."""
    related = {case_id}
    for rtype in ("candidate", "flag", "decision", "draft"):
        related |= {r.rid for r in store.all(rtype) if r.body.get("case_id") == case_id}
    return [e for e in store.audit() if e["rid"] in related]


# ------------------------------------------------------------- B9 demo tool: payments arriving live

def upload_payments(store: Store, filename: str, data: bytes, as_of: date):
    """Import an uploaded Zelle export, then run the Case Engine and prepare drafts, as the screen's
    button does after any import: a draft must never cite a balance a new payment changed (R8, CH-31).
    Repeats are skipped as for any import (R10). Returns the import report."""
    from .case_engine import CaseEngine
    from .drafting import prepare_drafts
    from .payment_intake import import_zelle_text
    report = import_zelle_text(store, filename, data.decode("utf-8-sig"))
    CaseEngine(store).run(as_of)
    prepare_drafts(store, as_of)
    return report


# ------------------------------------------------------------- the owner decides from his page

def _resolution_text(dtype: str, note: str, amount: Optional[float], when: Optional[str]) -> str:
    text = dtype[0].upper() + dtype[1:]
    if when:
        d = date.fromisoformat(when)
        day = f"{d:%b} {d.day}"
        text += f": ${amount:,.0f} by {day}" if dtype == "payment plan" and amount else f" until {day}"
    if note:
        text += f": {note}" if not (dtype == "payment plan" and amount and when) else f". {note}"
    return text


def decide_on_flag(store: Store, user: User, flag_id: str, dtype: str, note: str = "",
                   amount: Optional[float] = None, when: Optional[str] = None,
                   as_of: Optional[date] = None) -> str:
    """The owner answers a flag with a decision (FR-15): the decision is recorded on the flag's case,
    the flag is resolved with that decision as its resolution, and the Case Engine runs so the case
    follows it (grace or a plan -> Promised, close -> Closed). Owner only (C4); a refused or
    incomplete decision writes nothing. Returns the decision ID."""
    from .case_engine import CaseEngine
    from .drafting import prepare_drafts
    flag = store.get("flag", flag_id)
    if flag is None or flag.status != "Open":
        raise ValueError(f"{flag_id} is not an open flag")
    did = record_decision(store, user, flag.body["case_id"], dtype, note, amount, when)
    resolve_flag(store, user, flag_id, _resolution_text(dtype, note, amount, when))
    if as_of is not None:
        CaseEngine(store).run(as_of)
        prepare_drafts(store, as_of)
    return did
