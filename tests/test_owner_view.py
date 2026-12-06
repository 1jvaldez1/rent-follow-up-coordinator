"""Owner view (CH-33): John's day at a glance.

The view only reads the store; the owner's actions go through the workbench, so the role checks
are the same ones. Only the owner texts tenants (C5): drafts show here and in no staff count.
Evidence for NFR-07: what needs the owner today is listed on one screen.
"""

from datetime import date
from pathlib import Path

import pytest

from rent_coordinator.case_engine import CaseEngine
from rent_coordinator.demo import OWNER, REVIEWER, load_november
from rent_coordinator.drafting import prepare_drafts
from rent_coordinator.owner_view import owner_day
from rent_coordinator.workbench import NotAllowed, approve_draft, mark_sent, resolve_flag

from .test_drafting import confirm_from_key

ROOT = Path(__file__).resolve().parents[1]
AS_OF = date(2026, 11, 30)


@pytest.fixture
def nov(store):
    load_november(store)
    prepare_drafts(store, AS_OF)
    return store


def test_month_totals_add_up_from_the_cases(nov):
    day = owner_day(nov, AS_OF)
    cases = [c for c in nov.all("case") if c.body["period"] == "2026-11"]
    assert day.due == sum(c.body["amount_due"] for c in cases)
    assert day.outstanding == sum(max(c.body["balance"], 0) for c in cases)
    assert day.collected == day.due - day.outstanding
    assert day.tenants_owing == sum(1 for c in cases if c.body["balance"] > 0)
    assert sum(day.status_counts.values()) == len(cases)


def test_view_changes_no_record(nov):
    before = len(nov.audit())
    owner_day(nov, AS_OF)
    assert len(nov.audit()) == before


def test_every_waiting_draft_is_listed_for_the_owner_and_not_for_staff(nov):
    day = owner_day(nov, AS_OF)
    assert {d["draft_id"] for d in day.to_approve} == {d.rid for d in nov.all("draft", status="Draft")}
    assert day.to_approve and not day.to_send
    assert not [k for k in day.staff if "draft" in k]


def test_spanish_draft_shows_english_for_the_owner(nov):
    es = [d for d in owner_day(nov, AS_OF).to_approve if d["language"] == "es"]
    assert es
    for d in es:
        assert d["english"].startswith("Hi,") and d["text"].startswith("Hola")


def test_approved_draft_moves_to_send_then_leaves_when_marked_sent(nov):
    did = owner_day(nov, AS_OF).to_approve[0]["draft_id"]
    approve_draft(nov, OWNER, did)
    assert did in [d["draft_id"] for d in owner_day(nov, AS_OF).to_send]
    mark_sent(nov, OWNER, did)
    day = owner_day(nov, AS_OF)
    assert did not in [d["draft_id"] for d in day.to_send + day.to_approve]


def test_only_the_owner_texts_tenants(nov):
    did = owner_day(nov, AS_OF).to_approve[0]["draft_id"]
    with pytest.raises(NotAllowed):
        approve_draft(nov, REVIEWER, did)
    approve_draft(nov, OWNER, did)
    with pytest.raises(NotAllowed):
        mark_sent(nov, REVIEWER, did)
    refused = {e["action"] for e in nov.audit() if e["outcome"] == "Refused" and e["rid"] == did}
    assert refused == {"approve_draft", "mark_sent"}                     # both attempts logged (NFR-02)
    assert nov.get("draft", did).status == "Approved"


def test_conflict_is_listed_to_decide_before_other_reasons_and_leaves_when_resolved(nov):
    cid, _ = confirm_from_key(nov, "EN04", "payment claim")       # says paid; no payment on record
    CaseEngine(nov).run(AS_OF)
    day = owner_day(nov, AS_OF)
    line = next(l for l in day.decide if l.case_id == cid)
    assert any(i["reason"] == "conflict" for i in line.items)
    assert any(i["reason"] == "conflict" for i in day.decide[0].items)   # conflicts come first
    for i in line.items:
        resolve_flag(nov, OWNER, i["flag_id"], "checked the bank app")
    assert cid not in [l.case_id for l in owner_day(nov, AS_OF).decide]


def test_broken_promise_is_listed_on_its_own(nov):
    cid, _ = confirm_from_key(nov, "EN01", "firm promise")       # L066: $1,750 by Nov 20, not paid
    CaseEngine(nov).run(AS_OF)
    day = owner_day(nov, AS_OF)
    line = next(l for l in day.broken_promises if l.case_id == cid)
    assert all(i["reason"] == "broken" for i in line.items)
    assert not [i for l in day.decide for i in l.items if i["reason"] == "broken"]


def test_promise_due_today_is_listed(nov):
    cid, _ = confirm_from_key(nov, "EN01", "firm promise")
    CaseEngine(nov).run(date(2026, 11, 19))
    assert nov.get("case", cid).status == "Promised"
    assert cid in [p["case_id"] for p in owner_day(nov, date(2026, 11, 20)).promises_today]


def test_staff_counts_match_the_queues(nov):
    from rent_coordinator.queues import manual_queues
    day = owner_day(nov, AS_OF)
    for kind, items in manual_queues(nov).items():
        assert day.staff[kind] == len(items)


# ----------------------------------------------------- the screen

def test_screen_owner_approves_and_marks_sent(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    from rent_coordinator.store import Store
    s = Store(str(tmp_path / "demo.db"))
    load_november(s)
    prepare_drafts(s, AS_OF)
    waiting = len(s.all("draft", status="Draft"))
    s.close()

    at = testing.AppTest.from_file(str(ROOT / "app" / "owner_app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    assert any(f"Texts to approve ({waiting})" in h.value for h in at.subheader)
    assert any("Staff is handling" in m.value for m in at.markdown)
    next(b for b in at.button if b.label == "Approve").click().run()
    assert not at.exception
    assert any(f"Texts to approve ({waiting - 1})" in h.value for h in at.subheader)
    assert any("Approved, to send (1)" in h.value for h in at.subheader)
    next(b for b in at.button if b.label == "I sent it").click().run()
    assert not at.exception
    assert not any("Approved, to send" in h.value for h in at.subheader)


def test_screen_without_data_says_so(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "none.db"))
    at = testing.AppTest.from_file(str(ROOT / "app" / "owner_app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    assert any("Load the demo data" in i.value for i in at.info)


def test_conflicts_come_before_overdue_cases(nov):
    confirm_from_key(nov, "EN04", "payment claim")
    later = date(2026, 12, 20)                         # other late cases now pass the days-overdue limit
    CaseEngine(nov).run(later)
    ranks = [min(0 if i["reason"] == "conflict" else 1 for i in l.items) for l in owner_day(nov, later).decide]
    assert 0 in ranks and 1 in ranks
    assert ranks == sorted(ranks)


# ----------------------------------------------------- plain words for the owner (Dec 5)

def _plain(day, lease_id, reason):
    return [i["plain"] for l in day.decide + day.broken_promises if l.lease_id == lease_id
            for i in l.items if i["reason"] == reason]


@pytest.mark.parametrize("thread_id, ctype, lease_id, reason, expected", [
    ("EN01", "firm promise", "L066", "broken",
     "L066 promised $1,750 by Nov 20 and did not pay by then."),
    ("EN04", "payment claim", "L002", "conflict",
     "L002 says they paid on Nov 16. Records show $0. 2 payments with no tenant could be theirs."),
    ("EN02", "payment claim", "L062", "conflict",
     "L062 says they paid $600 on Nov 9. Records show $525."),
    ("EN06", "arrangement claim", "L041", "conflict",
     "L041 says owner allowed paying on the 25th. The lease says $1,150 due on the 5th."),
])
def test_owner_sees_each_flag_as_one_plain_sentence(nov, thread_id, ctype, lease_id, reason, expected):
    confirm_from_key(nov, thread_id, ctype)
    CaseEngine(nov).run(AS_OF)
    plain = _plain(owner_day(nov, AS_OF), lease_id, reason)
    assert len(plain) == 1
    assert plain[0] == expected
    assert "Owner" not in plain[0] and "Nothing was changed" not in plain[0]     # engine wording stays in the details


def test_sensitive_mention_in_plain_words(nov):
    from rent_coordinator.store import Actor
    from rent_coordinator.workbench import review_candidate
    nov.write(Actor("E6"), "candidate", "K-test-sensitive", "Candidate", {       # L022 is still owing
        "case_id": "C-L022-2026-11", "type": "sensitive mention", "amount": None, "date": None,
        "message_ids": ["SMS00004"], "made_on": "2026-11-12", "note": "hardship: work hours cut"})
    review_candidate(nov, REVIEWER, "K-test-sensitive", "confirm")
    CaseEngine(nov).run(AS_OF)
    assert _plain(owner_day(nov, AS_OF), "L022", "sensitive") == ["L022 mentioned hardship: work hours cut."]


def test_overdue_case_in_plain_words(nov):
    later = date(2026, 12, 20)
    CaseEngine(nov).run(later)
    day = owner_day(nov, later)
    overdue = [i["plain"] for l in day.decide for i in l.items if i["reason"] == "days_overdue"]
    assert overdue and all(p.endswith("days past the late date.") for p in overdue)


def test_flag_without_facts_falls_back_to_the_engine_message(nov):
    confirm_from_key(nov, "EN01", "firm promise")
    CaseEngine(nov).run(AS_OF)
    f = next(f for f in nov.all("flag", status="Open") if f.body["reason"] == "broken")
    body = {k: v for k, v in f.body.items() if k != "facts"}              # a flag raised before facts were kept
    nov.write(nov_actor(), "flag", f.rid, "Open", body)
    item = next(i for l in owner_day(nov, AS_OF).broken_promises for i in l.items if i["flag_id"] == f.rid)
    assert item["plain"] == f.body["message"]


def nov_actor():
    from rent_coordinator.store import Actor
    return Actor("E5")


@pytest.mark.parametrize("reason, facts, expected", [
    ("broken", {"what": "plan", "amount": 400, "date": "2026-12-01"}, "L900 missed the payment plan: $400 by Dec 1."),
    ("broken", {"what": "promise"}, "L900 did not keep an earlier promise."),
    ("ended_with_balance", {"balance": 887.5}, "L900's lease has ended with $887.50 still owed."),
    ("conflict", {"claim": "arrangement", "said": "landlord agreed tenant could pay on the 25th", "rent": 2075,
                  "due_day": 1}, "L900 says: landlord agreed tenant could pay on the 25th. The lease says $2,075 due on the 1st."),
    ("conflict", {"claim": "payment", "claimed": None, "made_on": "2026-11-06", "records": 0, "unmatched": 1},
     "L900 says they paid on Nov 6. Records show $0. 1 payment with no tenant could be theirs."),
    ("days_overdue", {}, "engine text"),                      # figures missing: the engine's words
])
def test_plain_sentence_for_each_reason(reason, facts, expected):
    from rent_coordinator.owner_view import plain_sentence
    assert plain_sentence("L900", reason, facts, "engine text") == expected


def test_screen_shows_the_plain_sentence_and_keeps_the_details(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    from rent_coordinator.store import Store
    s = Store(str(tmp_path / "demo.db"))
    load_november(s)
    confirm_from_key(s, "EN01", "firm promise")
    CaseEngine(s).run(AS_OF)
    s.close()
    at = testing.AppTest.from_file(str(ROOT / "app" / "owner_app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    assert any(m.value == r"L066 promised \$1,750 by Nov 20 and did not pay by then." for m in at.markdown)
    assert any(e.label == "Details" for e in at.expander)
    assert any(c.value.endswith("not kept. Owner decides the next step.") for c in at.caption)   # engine words kept


def test_screen_escapes_dollar_signs_so_amounts_are_not_read_as_math(tmp_path, monkeypatch):
    """Streamlit renders text between two $ signs as LaTeX: '$600 ... $525' came out garbled."""
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    from rent_coordinator.store import Store
    s = Store(str(tmp_path / "demo.db"))
    load_november(s)
    confirm_from_key(s, "EN02", "payment claim")
    CaseEngine(s).run(AS_OF)
    s.close()
    at = testing.AppTest.from_file(str(ROOT / "app" / "owner_app.py"), default_timeout=60)
    at.run()
    assert any(m.value == r"L062 says they paid \$600 on Nov 9. Records show \$525." for m in at.markdown)
    assert not [c.value for c in at.caption if "$" in c.value.replace(r"\$", "")]


def test_broken_promise_sentence_stays_true_after_the_tenant_pays(nov, tmp_path):
    """Found in the B9 dry run: after L066's $1,750 arrived and her case closed, the open flag (still
    the owner's to resolve, C4) said "It has not come in"."""
    from rent_coordinator.payment_intake import import_zelle
    confirm_from_key(nov, "EN01", "firm promise")
    CaseEngine(nov).run(AS_OF)
    f = tmp_path / "late_payment.csv"
    f.write_text("txn_id,date,sender_name,amount,type,ref_txn_id,memo\n"
                 "ZL79001,2026-11-30,Ashley Harris,1750.00,ZELLE_IN,,rent nov\n", encoding="utf-8")
    import_zelle(nov, f)
    CaseEngine(nov).run(AS_OF)
    assert nov.get("case", "C-L066-2026-11").status == "Closed"
    assert _plain(owner_day(nov, AS_OF), "L066", "broken") == [
        "L066 promised $1,750 by Nov 20 and did not pay by then. Since paid in full."]


# ----------------------------------------------------- the order of clicks must not change what the owner sees

@pytest.mark.parametrize("run_between", [False, True])
def test_promise_broken_on_an_escalated_case_still_reaches_the_owner(nov, run_between):
    """Found in the Dec 5 dry run: confirm L062's payment claim, run the Case Engine (the conflict
    escalates the case), then confirm her promise and run again: no broken promise for the owner.
    Confirming both before the first run showed it. Same facts, same page, whatever the order."""
    confirm_from_key(nov, "EN02", "payment claim")
    if run_between:
        CaseEngine(nov).run(AS_OF)
        assert nov.get("case", "C-L062-2026-11").status == "Escalated"
    confirm_from_key(nov, "EN02", "firm promise")
    CaseEngine(nov).run(AS_OF)
    assert _plain(owner_day(nov, AS_OF), "L062", "broken") == ["L062 promised $600 by Nov 25 and did not pay by then."]
    assert nov.get("case", "C-L062-2026-11").body["broken_promises"]       # counted for R7 too


# ----------------------------------------------------- the owner decides from his page (Dec 5)

def _l062_broken_flag(nov):
    confirm_from_key(nov, "EN02", "firm promise")
    CaseEngine(nov).run(AS_OF)
    return next(f.rid for f in nov.all("flag", status="Open")
                if f.body["case_id"] == "C-L062-2026-11" and f.body["reason"] == "broken")


def test_owner_grants_grace_from_his_page_and_the_case_follows(nov):
    from rent_coordinator.workbench import decide_on_flag
    fid = _l062_broken_flag(nov)
    decide_on_flag(nov, OWNER, fid, "grace", note="Lost hours at work", when="2026-12-10", as_of=AS_OF)
    case = nov.get("case", "C-L062-2026-11")
    assert case.status == "Promised" and case.body["follow_up_date"] == "2026-12-10"
    flag = nov.get("flag", fid)
    assert flag.status == "Resolved" and flag.body["resolution"] == "Grace until Dec 10: Lost hours at work"
    d = [d for d in nov.all("decision") if d.body["case_id"] == "C-L062-2026-11"]
    assert len(d) == 1 and d[0].body["user"] == OWNER.name and d[0].body["type"] == "grace"


def test_payment_plan_records_the_amount_and_date(nov):
    from rent_coordinator.workbench import decide_on_flag
    fid = _l062_broken_flag(nov)
    decide_on_flag(nov, OWNER, fid, "payment plan", amount=300, when="2026-12-05", as_of=AS_OF)
    assert nov.get("flag", fid).body["resolution"] == "Payment plan: $300 by Dec 5"
    case = nov.get("case", "C-L062-2026-11")
    assert case.status == "Promised" and case.body["active_promise"]["amount"] == 300


def test_a_note_resolves_the_flag_and_leaves_the_case_alone(nov):
    from rent_coordinator.workbench import decide_on_flag
    fid = _l062_broken_flag(nov)
    before = nov.get("case", "C-L062-2026-11")
    decide_on_flag(nov, OWNER, fid, "note", note="Will call her Monday", as_of=AS_OF)
    assert nov.get("flag", fid).body["resolution"] == "Note: Will call her Monday"
    after = nov.get("case", "C-L062-2026-11")
    assert (after.status, after.body["balance"]) == (before.status, before.body["balance"])


def test_grace_without_a_date_is_refused_and_writes_nothing(nov):
    from rent_coordinator.workbench import decide_on_flag
    fid = _l062_broken_flag(nov)
    before = len(nov.audit())
    with pytest.raises(ValueError, match="date"):
        decide_on_flag(nov, OWNER, fid, "grace", as_of=AS_OF)
    assert len(nov.audit()) == before and nov.get("flag", fid).status == "Open"


def test_staff_cannot_decide(nov):
    from rent_coordinator.workbench import NotAllowed, decide_on_flag
    fid = _l062_broken_flag(nov)
    with pytest.raises(NotAllowed):
        decide_on_flag(nov, REVIEWER, fid, "close", as_of=AS_OF)
    assert nov.get("flag", fid).status == "Open" and not nov.all("decision")


def test_screen_decision_form(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    from rent_coordinator.store import Store
    s = Store(str(tmp_path / "demo.db"))
    load_november(s)
    fid = _l062_broken_flag(s)
    s.close()
    at = testing.AppTest.from_file(str(ROOT / "app" / "owner_app.py"), default_timeout=60)
    at.run()
    at.selectbox(key=f"t-{fid}").set_value("grace").run()
    at.date_input(key=f"w-{fid}").set_value(date(2026, 12, 10)).run()
    at.button(key=f"r-{fid}").click().run()
    assert not at.exception
    s = Store(str(tmp_path / "demo.db"))
    assert s.get("case", "C-L062-2026-11").status == "Promised"
    assert s.get("flag", fid).status == "Resolved"


def test_a_flag_is_decided_once(nov):
    from rent_coordinator.workbench import decide_on_flag
    fid = _l062_broken_flag(nov)
    decide_on_flag(nov, OWNER, fid, "close", as_of=AS_OF)
    with pytest.raises(ValueError, match="not an open flag"):
        decide_on_flag(nov, OWNER, fid, "grace", when="2026-12-10", as_of=AS_OF)
    assert len(nov.all("decision")) == 1


def test_screen_done_waits_for_a_complete_decision(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    from rent_coordinator.store import Store
    s = Store(str(tmp_path / "demo.db"))
    load_november(s)
    fid = _l062_broken_flag(s)
    s.close()
    at = testing.AppTest.from_file(str(ROOT / "app" / "owner_app.py"), default_timeout=60)
    at.run()
    assert at.button(key=f"r-{fid}").disabled                         # nothing chosen
    at.selectbox(key=f"t-{fid}").set_value("grace").run()
    assert at.button(key=f"r-{fid}").disabled                         # grace needs a date
    at.date_input(key=f"w-{fid}").set_value(date(2026, 12, 10)).run()
    assert not at.button(key=f"r-{fid}").disabled
    at.selectbox(key=f"t-{fid}").set_value("note").run()
    assert at.button(key=f"r-{fid}").disabled                         # a note needs words
