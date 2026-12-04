"""B8 acceptance tests: drafts from approved templates, owner approval, conflicts, withdrawal.

Done when (Assignment 2, Section 8.2): FR-07, FR-12, FR-13 and FR-14 tests pass; templates
reviewed in both languages (NFR-11, NFR-12). The first group checks the templates themselves,
the second runs drafting on the November data, the third tests each rule on a small lease.
"""

import csv
import string
from datetime import date
from pathlib import Path

import pytest

from rent_coordinator.case_engine import CaseEngine
from rent_coordinator.demo import OWNER, REVIEWER, load_november
from rent_coordinator.drafting import fill, prepare_drafts
from rent_coordinator.message_templates import KINDS, LEGAL_WORDS, MAX_LENGTH, TEMPLATES
from rent_coordinator.queues import daily_list
from rent_coordinator.store import Actor, WriteRefused
from rent_coordinator.workbench import (NotAllowed, StaleDraft, approve_draft, mark_sent, resolve_flag,
                                        review_candidate)

DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic"
AS_OF = date(2026, 11, 30)


def key(name):
    with (DATA / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def drafts_for(store, cid, status=None):
    return [d for d in store.all("draft", status=status) if d.body["case_id"] == cid]


# ===================================================== the templates (C9, NFR-07, NFR-11, NFR-12)

def fields(text):
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


@pytest.mark.parametrize("kind", KINDS)
def test_c9_every_template_has_english_and_spanish_with_the_same_fields(kind):
    assert set(TEMPLATES[kind]) == {"en", "es"}
    assert fields(TEMPLATES[kind]["en"]) == fields(TEMPLATES[kind]["es"])


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("lang", ["en", "es"])
def test_nfr12_no_template_has_legal_or_fee_wording(kind, lang):
    text = TEMPLATES[kind][lang].lower()
    assert not [w for w in LEGAL_WORDS if w in text]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("lang", ["en", "es"])
def test_nfr07_longest_possible_draft_fits(kind, lang):
    # Largest amounts and the longest month and weekday names in either language.
    worst = {"balance": 99999.99, "period": "2026-09", "amount": 99999.99, "date": "2026-09-30"}
    assert len(fill(kind, lang, worst)) <= MAX_LENGTH


# ===================================================== November data

@pytest.fixture
def nov(store):
    load_november(store)
    prepare_drafts(store, AS_OF)
    return store


def test_fr12_each_late_case_gets_one_reminder_citing_its_balance(nov):
    late = [c for c in nov.all("case") if c.status in ("Late", "Partial")]
    assert late
    for c in late:
        ds = drafts_for(nov, c.rid)
        assert len(ds) == 1, c.rid
        d = ds[0]
        assert d.status == "Draft" and d.body["kind"] == "late_reminder"
        assert d.body["cited_balance"] == c.body["balance"]
        assert f"{c.body['balance']:,.0f}" in d.body["text"]


def test_nfr11_every_draft_is_its_template_word_for_word(nov):
    """Same wording for every tenant: only the amounts and dates change."""
    ds = nov.all("draft")
    assert ds
    for d in ds:
        b = d.body
        assert b["text"] == fill(b["kind"], b["language"], b["values"])
        assert b["template_version"]


def test_fr16_spanish_tenant_gets_spanish_draft_with_english_beside_it(nov):
    es = [d for d in nov.all("draft") if d.body["language"] == "es"]
    en = [d for d in nov.all("draft") if d.body["language"] == "en"]
    assert es and en
    for d in es:
        assert d.body["text"].startswith("Hola") and d.body["translation"].startswith("Hi")
        assert d.body["translation"] == fill(d.body["kind"], "en", d.body["values"])
    assert all(d.body["translation"] is None for d in en)


def test_escalated_due_and_closed_cases_get_no_draft(nov):
    for c in nov.all("case"):
        if c.status in ("Escalated", "Closed", "Due"):
            assert not drafts_for(nov, c.rid), c.rid


def test_preparing_again_drafts_nothing_new(nov):
    before = {d.rid for d in nov.all("draft")}
    report = prepare_drafts(nov, AS_OF)
    assert report.drafted == [] and {d.rid for d in nov.all("draft")} == before


def test_c2_drafting_writes_draft_status_only(nov):
    events = [e for e in nov.audit("draft") if e["outcome"] == "Accepted"]
    assert events and all(e["actor"] == "E6" for e in events)
    d = nov.all("draft")[0]
    with pytest.raises(WriteRefused):
        nov.write(Actor("E6"), "draft", d.rid, "Approved", d.body)


def test_fr12_reviewer_cannot_approve_and_owner_can(nov):
    d = nov.all("draft")[0]
    with pytest.raises(NotAllowed):
        approve_draft(nov, REVIEWER, d.rid)
    assert nov.get("draft", d.rid).status == "Draft"
    approve_draft(nov, OWNER, d.rid)
    mark_sent(nov, OWNER, d.rid)
    assert nov.get("draft", d.rid).status == "Sent"


def test_daily_list_shows_drafts_waiting_for_the_owner(nov):
    d = nov.all("draft")[0]
    item = next(i for i in daily_list(nov, AS_OF) if i.case_id == d.body["case_id"])
    assert d.rid in item.drafts and any("draft" in w for w in item.why)


# ----------------------------------------------------- FR-13 conflicts on the November threads

def confirm_from_key(store, thread_id, ctype):
    """Confirm the hand-labeled candidate of one thread, as a reviewer would."""
    k = next(r for r in key("answer_key_threads.csv") if r["thread_id"] == thread_id and r["type"] == ctype)
    mids = k["message_ids"].split()
    made_on = min(store.get("message", m).body["time"][:10] for m in mids)
    kid = f"K-{thread_id}-{ctype.replace(' ', '_')}"
    store.write(Actor("E6"), "candidate", kid, "Candidate", {
        "case_id": k["case_id"], "type": ctype, "amount": float(k["amount"]) if k["amount"] else None,
        "date": k["date"] or None, "message_ids": mids, "made_on": made_on, "note": k["note"]})
    review_candidate(store, REVIEWER, kid, "confirm")
    return k["case_id"], kid


@pytest.mark.parametrize("thread_id, conflict", [
    ("EN04", True),     # "already paid through Zelle on the 1st": no payment on record
    ("ES04", False),    # "ya le pagué el primero": a payment of $1,175 is on record, no amount named
    ("EN11", False),    # "Sent rent, thanks!": paid in full
    ("EN02", True),     # "I sent $600 today": the records show $525
    ("ES02", True),     # "le mandé $650 hoy": nothing matched for this tenant
    ("EN15", True),     # "I sent what I could": nothing on record
])
def test_fr13_payment_claim_conflict_only_when_records_disagree(nov, thread_id, conflict):
    cid, kid = confirm_from_key(nov, thread_id, "payment claim")
    balance = nov.get("case", cid).body["balance"]
    CaseEngine(nov).run(AS_OF)
    flag = nov.get("flag", f"F-{cid}-conflict-{kid}")
    assert (flag is not None) == conflict
    assert nov.get("case", cid).body["balance"] == balance             # no value changes
    if conflict:
        assert flag.status == "Open" and flag.body["reason"] == "conflict"
        assert kid in flag.body["source_links"] and "Owner records which applies" in flag.body["message"]


def test_fr13_arrangement_claim_flags_and_leaves_the_rent_roll_alone(nov):
    terms = {t.rid: (t.status, t.version, t.body["value"]) for t in nov.all("rent_term")}
    cid, kid = confirm_from_key(nov, "EN06", "arrangement claim")
    CaseEngine(nov).run(AS_OF)
    flag = nov.get("flag", f"F-{cid}-conflict-{kid}")
    assert flag.status == "Open" and "25th" in flag.body["message"] and "due on day 5" in flag.body["message"]
    assert {t.rid: (t.status, t.version, t.body["value"]) for t in nov.all("rent_term")} == terms


def test_fr14_conflict_escalates_and_withdraws_the_case_draft(nov):
    cid, kid = confirm_from_key(nov, "EN04", "payment claim")
    [d] = drafts_for(nov, cid)
    CaseEngine(nov).run(AS_OF)
    assert nov.get("case", cid).status == "Escalated"
    assert nov.get("draft", d.rid).status == "Withdrawn"                  # R8
    resolve_flag(nov, OWNER, f"F-{cid}-conflict-{kid}", "Checked the bank: no payment. Tenant told.")
    assert nov.get("flag", f"F-{cid}-conflict-{kid}").status == "Resolved"


def test_fr13_conflict_on_an_already_escalated_case_is_still_flagged(nov):
    cid, _ = confirm_from_key(nov, "EN04", "payment claim")
    CaseEngine(nov).run(AS_OF)
    esc = nov.get("case", cid)
    assert esc.status == "Escalated"
    nov.write(Actor("E6"), "candidate", "K-esc", "Candidate", {"case_id": esc.rid, "type": "payment claim",
              "amount": 5000.0, "message_ids": ["M-test"], "made_on": "2026-11-20"})
    review_candidate(nov, REVIEWER, "K-esc", "confirm")
    CaseEngine(nov).run(AS_OF)
    assert nov.get("flag", f"F-{esc.rid}-conflict-K-esc") is not None


# ===================================================== rule by rule, one small lease

def one_lease(store, lid="L900", rent=1200, due_day=1, grace=5, language="en"):
    e1, e8 = Actor("E1"), Actor("E8", REVIEWER)
    store.write(e1, "lease", lid, "Current", {"unit_id": "U900", "payers": ["Pat Tenant"], "language": language})
    for term, value in [("rent", rent), ("due_day", due_day), ("grace_days", grace), ("late_fee", 50),
                        ("start_date", "2026-11-01"), ("end_date", "2027-10-31")]:
        body = {"lease_id": lid, "term": term, "value": value, "source": {"file": "x", "field": "y"}}
        store.write(e1, "rent_term", f"{lid}:{term}", "Candidate", body)
        store.write(e8, "rent_term", f"{lid}:{term}", "Confirmed", body)
    return f"C-{lid}-2026-11"


def pay(store, pid, day, amount, lid="L900"):
    store.write(Actor("E2"), "payment", pid, "Matched", {"payment_id": pid, "source_file": "t", "source_row": pid,
                                                        "date": day, "amount": amount, "lease_id": lid})


def candidate(store, kid, cid, ctype, amount=None, when=None, made_on="2026-11-10"):
    body = {"case_id": cid, "type": ctype, "amount": amount, "date": when, "made_on": made_on, "message_ids": ["M1"]}
    store.write(Actor("E6"), "candidate", kid, "Candidate", body)
    store.write(Actor("E8", REVIEWER), "candidate", kid, "Confirmed", body)


def run(store, day):
    CaseEngine(store).run(date.fromisoformat(day))
    return prepare_drafts(store, date.fromisoformat(day))


def test_r8_payment_changes_balance_withdraws_and_redrafts(store):
    cid = one_lease(store)
    run(store, "2026-11-10")
    [d1] = drafts_for(store, cid)
    assert d1.body["cited_balance"] == 1200
    pay(store, "P1", "2026-11-12", 500)
    run(store, "2026-11-13")
    w = store.get("draft", d1.rid)
    assert w.status == "Withdrawn" and "balance changed" in w.body["withdrawn_reason"]
    [d2] = drafts_for(store, cid, "Draft")
    assert d2.body["cited_balance"] == 700 and "$700" in d2.body["text"]


def test_r8_approved_draft_is_withdrawn_too_and_sent_is_left_alone(store):
    cid = one_lease(store)
    run(store, "2026-11-10")
    [d] = drafts_for(store, cid)
    approve_draft(store, OWNER, d.rid)
    pay(store, "P1", "2026-11-12", 500)
    run(store, "2026-11-13")
    assert store.get("draft", d.rid).status == "Withdrawn"

    [d2] = drafts_for(store, cid, "Draft")
    approve_draft(store, OWNER, d2.rid)
    mark_sent(store, OWNER, d2.rid)
    pay(store, "P2", "2026-11-14", 700)
    run(store, "2026-11-15")
    assert store.get("draft", d2.rid).status == "Sent"                    # history is not rewritten
    assert store.get("case", cid).status == "Closed" and not drafts_for(store, cid, "Draft")


def test_r8_escalation_withdraws(store):
    cid = one_lease(store)
    run(store, "2026-11-10")
    [d] = drafts_for(store, cid)
    candidate(store, "K1", cid, "sensitive mention")
    run(store, "2026-11-11")
    assert store.get("case", cid).status == "Escalated"
    assert store.get("draft", d.rid).status == "Withdrawn"
    assert store.get("draft", d.rid).body["withdrawn_reason"] == "case escalated"


def test_r8_approval_checks_again_if_withdrawal_did_not_run(store, monkeypatch):
    """Two layers, as for C4: even if the Case Engine failed to withdraw a stale draft,
    the owner cannot approve it, and the attempt is logged."""
    cid = one_lease(store)
    run(store, "2026-11-10")
    [d] = drafts_for(store, cid)
    monkeypatch.setattr(CaseEngine, "_withdraw_drafts", lambda self, cid, as_of: 0)
    pay(store, "P1", "2026-11-12", 500)
    CaseEngine(store).run(date(2026, 11, 13))
    assert store.get("draft", d.rid).status == "Draft"
    with pytest.raises(StaleDraft):
        approve_draft(store, OWNER, d.rid)
    assert store.get("draft", d.rid).status == "Draft"
    assert any(e["control"] == "R8" and e["rid"] == d.rid for e in store.audit("draft"))


def test_no_reminder_before_the_late_date(store):
    cid = one_lease(store)                     # due the 1st, 5 days' grace: late on the 6th
    run(store, "2026-11-05")
    assert not drafts_for(store, cid)
    run(store, "2026-11-06")
    assert len(drafts_for(store, cid)) == 1


def test_promise_reminder_on_the_promise_date_not_before(store):
    cid = one_lease(store)
    candidate(store, "K1", cid, "firm promise", 600, "2026-11-20", made_on="2026-11-10")
    run(store, "2026-11-19")
    assert store.get("case", cid).status == "Promised" and not drafts_for(store, cid)
    run(store, "2026-11-20")
    [d] = drafts_for(store, cid)
    assert d.body["kind"] == "promise_reminder"
    assert "$600" in d.body["text"] and "Friday, November 20" in d.body["text"]


def test_spanish_promise_reminder_names_the_day_in_spanish(store):
    cid = one_lease(store, language="es")
    candidate(store, "K1", cid, "firm promise", 600, "2026-11-20", made_on="2026-11-10")
    run(store, "2026-11-20")
    [d] = drafts_for(store, cid)
    assert "viernes 20 de noviembre" in d.body["text"] and "Friday, November 20" in d.body["translation"]


def test_fr07_unclear_promise_gets_a_clarifying_question_and_no_date(store):
    cid = one_lease(store)
    candidate(store, "K1", cid, "unclear promise")
    run(store, "2026-11-10")
    case = store.get("case", cid)
    assert case.body.get("follow_up_date") is None
    [d] = drafts_for(store, cid)
    assert d.body["kind"] == "clarifying_question" and "date and the amount" in d.body["text"]
    assert "K1" in d.body["source_links"]
    approve_draft(store, OWNER, d.rid)
    mark_sent(store, OWNER, d.rid)
    q = store.get("queue_item", "Q-clarify-K1")
    assert q.status == "Done" and q.body["answered_by_draft"] == d.rid
    run(store, "2026-11-11")
    assert len(drafts_for(store, cid)) == 1                                # the question is not asked twice


def test_payment_claim_matching_a_payment_raises_no_conflict(store):
    cid = one_lease(store)
    pay(store, "P1", "2026-11-09", 600)
    candidate(store, "K1", cid, "payment claim", 600, made_on="2026-11-09")
    run(store, "2026-11-10")
    assert not [f for f in store.all("flag") if f.body["reason"] == "conflict"]


def test_payment_claim_before_the_latest_import_says_so(store):
    cid = one_lease(store)
    pay(store, "P0", "2026-10-30", 100, lid="L999")       # an import on the test clock's day
    candidate(store, "K1", cid, "payment claim", 600, made_on="2026-12-05")
    run(store, "2026-12-06")
    flag = store.get("flag", f"F-{cid}-conflict-K1")
    assert flag is not None and "before the claim" in flag.body["message"]


def test_escalated_case_gets_no_clarifying_question_either(store):
    """A hardship mention with a vague promise (like EN09): the owner decides, nothing is drafted."""
    cid = one_lease(store)
    candidate(store, "K1", cid, "sensitive mention")
    candidate(store, "K2", cid, "unclear promise")
    run(store, "2026-11-10")
    assert store.get("case", cid).status == "Escalated"
    assert store.get("queue_item", "Q-clarify-K2") is not None
    assert not drafts_for(store, cid)


def test_open_conflict_blocks_drafts_after_the_owner_grants_grace(store):
    """The owner can release an escalated case with grace and leave the conflict open. No draft is
    prepared while it is open, and a draft already there is withdrawn (R8)."""
    from rent_coordinator.workbench import record_decision
    cid = one_lease(store)
    candidate(store, "K1", cid, "payment claim", 600, made_on="2026-11-09")
    run(store, "2026-11-10")
    assert store.get("case", cid).status == "Escalated"
    record_decision(store, OWNER, cid, "grace", when="2026-11-20", amount=1200)
    run(store, "2026-11-20")
    assert store.get("case", cid).status == "Promised"
    assert not drafts_for(store, cid)
    store.write(Actor("E6"), "draft", "DR-x", "Draft", {"case_id": cid, "text": "Hi", "cited_balance": 1200})
    CaseEngine(store).run(date(2026, 11, 20))
    d = store.get("draft", "DR-x")
    assert d.status == "Withdrawn" and d.body["withdrawn_reason"] == "conflict open on the case"


def test_tenant_reply_replaces_the_waiting_late_reminder(store):
    """Found in the demo dry run (L008): a late reminder was waiting when the tenant replied with a vague
    promise, and the one-draft-per-case rule blocked the clarifying question."""
    cid = one_lease(store)
    run(store, "2026-11-10")
    [late] = drafts_for(store, cid)
    candidate(store, "K1", cid, "unclear promise")
    run(store, "2026-11-11")
    w = store.get("draft", late.rid)
    assert w.status == "Withdrawn" and w.body["withdrawn_reason"] == "replaced: the case now needs a clarifying question"
    [d] = drafts_for(store, cid, "Draft")
    assert d.body["kind"] == "clarifying_question"


def test_firm_promise_withdraws_the_waiting_late_reminder(store):
    """Once the tenant has said when they will pay, "let me know when you can pay" is the wrong message."""
    cid = one_lease(store)
    run(store, "2026-11-10")
    [late] = drafts_for(store, cid)
    approve_draft(store, OWNER, late.rid)
    candidate(store, "K1", cid, "firm promise", 1200, "2026-11-20", made_on="2026-11-11")
    run(store, "2026-11-11")
    w = store.get("draft", late.rid)
    assert w.status == "Withdrawn" and w.body["withdrawn_reason"] == "case is now Promised; no message is due yet"
    assert not drafts_for(store, cid, "Draft")
