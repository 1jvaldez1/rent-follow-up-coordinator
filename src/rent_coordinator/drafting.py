"""E6 drafting: follow-up messages filled from the approved templates (FR-07, FR-12, FR-16, C9).

Which cases get a draft:
  - Late or Partial, with no promise:      a late reminder citing the balance;
  - Promised, on or after the follow-up date, promise not yet kept:  a promise reminder;
  - a confirmed unclear promise (rule R6):  a clarifying question asking for a date and amount.
Escalated cases get none: the owner decides what happens next (R7). Nor does a case with an open
conflict, until the owner records which applies. Due and Closed cases get none.

Every draft cites the case balance it was written against. The Case Engine withdraws it when a
payment changes that balance, a conflict opens, or the case is escalated (R8), and the owner
cannot approve a draft that has gone stale.

E6 writes Draft status only (C2). Approving and marking Sent are the owner's (C4, C5). There is
no send function anywhere in the system. Drafting does not use the GenAI service, so it keeps
working during an outage (NFR-16).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from .message_templates import MAX_LENGTH, MONTHS, TEMPLATE_VERSION, TEMPLATES, WEEKDAYS
from .store import Actor, Store

E6 = Actor("E6")
LIVE = ("Draft", "Approved")


@dataclass
class DraftReport:
    drafted: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)       # (case, reason)


def money(x: float) -> str:
    return f"${x:,.0f}" if float(x).is_integer() else f"${x:,.2f}"


def month_name(period: str, lang: str) -> str:
    return MONTHS[lang][int(period[5:7]) - 1]


def date_words(iso: str, lang: str) -> str:
    d = date.fromisoformat(iso)
    if lang == "es":
        return f"{WEEKDAYS['es'][d.weekday()]} {d.day} de {MONTHS['es'][d.month - 1]}"
    return f"{WEEKDAYS['en'][d.weekday()]}, {MONTHS['en'][d.month - 1]} {d.day}"


def fill(kind: str, lang: str, values: dict) -> str:
    """Fill one template. The values are formatted for the language here, so templates hold only words."""
    v = {"balance": money(values["balance"]), "month": month_name(values["period"], lang)}
    if values.get("amount") is not None:
        v["amount"] = money(values["amount"])
    if values.get("date"):
        v["date"] = date_words(values["date"], lang)
    text = TEMPLATES[kind][lang].format(**v)
    if len(text) > MAX_LENGTH:                                     # NFR-07; a test checks the worst case
        raise ValueError(f"{kind}/{lang} draft is {len(text)} characters; limit {MAX_LENGTH}")
    return text


def _drafts(store: Store, case_id: str) -> list:
    return [d for d in store.all("draft") if d.body.get("case_id") == case_id]


def _already(store: Store, case_id: str, kind: str, key: str, balance: float) -> Optional[str]:
    """Why no new draft is needed: one is waiting, or the same message was already sent."""
    for d in _drafts(store, case_id):
        if d.status in LIVE:
            return f"draft {d.rid} is {d.status}"
        if d.status == "Sent" and d.body.get("kind") == kind and d.body.get("key") == key:
            return f"same message already sent ({d.rid})"
        if d.status == "Sent" and kind == "late_reminder" and d.body.get("cited_balance") == balance:
            # The tenant was already written to about this balance (for example asked to clarify a
            # promise): no reminder until the balance changes. Found by test: the first version drafted
            # a late reminder the day after the clarifying question went out.
            return f"tenant already written to about this balance ({d.rid})"
    return None


def _write(store: Store, case, lease, kind: str, key: str, values: dict, links: list[str], as_of: date) -> str:
    lang = lease.body.get("language", "en")
    lang = lang if lang in ("en", "es") else "en"
    n = len([d for d in store.all("draft") if d.rid.startswith(f"DR-{case.rid}-")]) + 1
    did = f"DR-{case.rid}-{n}"
    store.write(E6, "draft", did, "Draft", {
        "case_id": case.rid, "lease_id": lease.rid, "kind": kind, "key": key, "language": lang,
        "text": fill(kind, lang, values),
        "translation": fill(kind, "en", values) if lang != "en" else None,     # FR-16: English beside Spanish
        "cited_balance": values["balance"], "values": values, "template_version": TEMPLATE_VERSION,
        "source_links": links, "drafted_for": as_of.isoformat(),
        "drafted_at": store.clock().isoformat(timespec="seconds")})
    return did


def needed_draft(store: Store, case, as_of: date) -> Optional[tuple]:
    """The one message a case needs today, as (kind, key, source links, extra values), or None.
    Used by drafting, and by the Case Engine to withdraw a draft that no longer fits (R8, CH-32)."""
    b = case.body
    if case.status in ("Escalated", "Closed"):
        return None
    if any(f.body.get("case_id") == case.rid and f.body.get("reason") == "conflict"
           for f in store.all("flag", status="Open")):
        return None
    for q in sorted(store.all("queue_item", status="Open"), key=lambda q: q.rid):          # FR-07, R6
        if q.body.get("kind") == "clarifying_question" and q.body.get("case_id") == case.rid:
            return "clarifying_question", q.body["candidate_id"], [q.body["candidate_id"]], {}
    if case.status == "Promised":
        promise = b.get("active_promise") or {}
        follow = b.get("follow_up_date")
        if not follow or date.fromisoformat(follow) > as_of:
            return None                                                    # not yet the promise date
        return ("promise_reminder", promise.get("source", ""), [promise.get("source", case.rid)],
                {"amount": b.get("still_expected", promise.get("amount")), "date": promise.get("date")})
    if case.status in ("Late", "Partial", "Promise broken"):
        return "late_reminder", f"{b['balance']:.2f}", [case.rid], {}
    return None


def prepare_drafts(store: Store, as_of: date) -> DraftReport:
    """Draft the follow-up messages today's cases need. Safe to run again: nothing is drafted twice."""
    report = DraftReport()
    for case in sorted(store.all("case"), key=lambda c: c.rid):
        need = needed_draft(store, case, as_of)
        if need is None:
            if case.status == "Escalated":
                report.skipped.append((case.rid, "case is Escalated; the owner decides"))
            continue
        kind, key, links, extra = need
        b = case.body
        why_not = _already(store, case.rid, kind, key, b["balance"])
        if why_not:
            report.skipped.append((case.rid, why_not))
            continue
        lease = store.get("lease", b["lease_id"])
        values = {"balance": b["balance"], "period": b["period"], **extra}
        report.drafted.append(_write(store, case, lease, kind, key, values, links, as_of))
    return report


def stale_reason(store: Store, draft) -> Optional[str]:
    """R8 at approval time: why a draft may no longer be approved, or None.
    Uses the case as of the last Case Engine run."""
    case = store.get("case", draft.body["case_id"])
    if case is None:
        return "its case no longer exists"
    if case.status == "Escalated":
        return "the case has been escalated"
    if case.status == "Closed" or case.body.get("balance") != draft.body.get("cited_balance"):
        return f"the balance is now {money(case.body.get('balance', 0))}, not {money(draft.body.get('cited_balance', 0))}"
    if any(f.body.get("case_id") == case.rid and f.body.get("reason") == "conflict"
           for f in store.all("flag", status="Open")):
        return "a conflict is open on the case"
    return None
