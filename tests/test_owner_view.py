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
