"""B5 acceptance tests: E7 daily list and queues, E8 workbench, roles, manual entry.

Done when (Assignment 2, Section 8.2): FR-09, FR-11 and FR-15 tests pass; reviewer attempts
at owner actions are refused (NFR-02, NFR-05).
"""

import csv
from datetime import date, datetime
from pathlib import Path

import pytest

from rent_coordinator.case_engine import CaseEngine
from rent_coordinator.demo import OWNER, REVIEWER, load_november
from rent_coordinator.queues import daily_list, import_status, manual_queues
from rent_coordinator.store import Actor, Store, WriteRefused
from rent_coordinator.workbench import (NotAllowed, approve_draft, case_history, end_lease, enter_candidate,
                                        mark_sent, record_decision, resolve_flag, review_candidate)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "synthetic"
AS_OF = date(2026, 11, 30)


def key(name):
    with (DATA / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def nov(store):
    load_november(store)
    return store


def thread_for(store, thread_id):
    rows = [k for k in key("answer_key_threads.csv") if k["thread_id"] == thread_id]
    return rows[0]["case_id"], rows[0]["message_ids"].split()


def propose(store, cid, ctype, mids, amount=None, when=None, kid="K1"):
    """Stand-in for E6 until B7: a Candidate written by the extraction element."""
    store.write(Actor("E6"), "candidate", kid, "Candidate",
                {"case_id": cid, "type": ctype, "amount": amount, "date": when, "message_ids": mids,
                 "made_on": "2026-11-08"})


# ===================================================== FR-11 daily list (E7)

def test_fr11_daily_list_holds_every_open_case_once(nov):
    items = daily_list(nov, AS_OF)
    ids = [i.case_id for i in items]
    assert len(ids) == len(set(ids)), "each case listed once"
    expected = {f"C-{k['lease_id']}-2026-11" for k in key("answer_key_cases.csv")
                if k["expected_state"] in ("Late", "Partial")}
    assert set(ids) == expected


def test_fr11_most_urgent_first(nov):
    items = daily_list(nov, AS_OF)
    late = [i for i in items if i.state == "Late"]
    partial = [i for i in items if i.state == "Partial"]
    assert items.index(late[0]) < items.index(partial[0])
    assert [i.days_overdue for i in late] == sorted((i.days_overdue for i in late), reverse=True)


def test_fr11_case_with_candidate_to_review_is_listed_with_reason(nov):
    cid, mids = thread_for(nov, "EN11")              # thread on a tenant who paid: case is Closed
    propose(nov, cid, "payment claim", mids)
    item = next(i for i in daily_list(nov, AS_OF) if i.case_id == cid)
    assert item.state == "Closed" and "1 candidate(s) to review" in item.why


def test_r9_import_status_and_stale_warning(nov):
    assert import_status(nov, AS_OF)["stale"] is False
    assert import_status(nov, date(2026, 12, 9))["stale"] is True


def test_manual_queues_hold_unmatched_payments_and_unknown_numbers(nov):
    q = manual_queues(nov)
    assert len(q["unmatched_payment"]) == 2 and len(q["unknown_number"]) == 2
    assert len(q["excess_payment"]) == 2


def test_e7_changes_no_record(nov):
    before = len(nov.audit())
    daily_list(nov, AS_OF); manual_queues(nov); import_status(nov, AS_OF)
    assert len(nov.audit()) == before


# ===================================================== FR-09 review (E8)

def test_fr09_confirmed_promise_drives_the_case(nov):
    cid, mids = thread_for(nov, "EN01")
    k = next(k for k in key("answer_key_threads.csv") if k["thread_id"] == "EN01" and k["type"] == "firm promise")
    propose(nov, cid, "firm promise", mids, float(k["amount"]), k["date"])
    review_candidate(nov, REVIEWER, "K1", "confirm")
    CaseEngine(nov).run(date(2026, 11, 12))
    case = nov.get("case", cid)
    assert case.status == "Promised" and case.body["follow_up_date"] == k["date"]


def test_fr09_correction_keeps_prior_value(nov):
    cid, mids = thread_for(nov, "EN01")
    propose(nov, cid, "firm promise", mids, 999, "2026-11-20")
    review_candidate(nov, REVIEWER, "K1", "correct", {"amount": 1750})
    hist = nov.history("candidate", "K1")
    assert (hist[0].body["amount"], hist[-1].body["amount"], hist[-1].status) == (999, 1750, "Corrected")


def test_fr09_rejected_candidate_changes_nothing(nov):
    cid, mids = thread_for(nov, "EN01")
    before = nov.get("case", cid).status
    propose(nov, cid, "firm promise", mids, 1750, "2026-11-20")
    review_candidate(nov, REVIEWER, "K1", "reject", note="tenant did not say this")
    CaseEngine(nov).run(AS_OF)
    assert nov.get("case", cid).status == before


def test_fr09_review_needs_a_waiting_candidate(nov):
    with pytest.raises(ValueError):
        review_candidate(nov, REVIEWER, "nope", "confirm")


def test_nfr16_manual_entry_works_without_genai(nov):
    """With no extraction at all, a person can still turn a text into a dated follow-up."""
    cid, mids = thread_for(nov, "EN19")
    k = next(k for k in key("answer_key_threads.csv") if k["thread_id"] == "EN19")
    kid = enter_candidate(nov, REVIEWER, cid, "firm promise", mids, float(k["amount"]), k["date"])
    assert nov.get("candidate", kid).status == "Confirmed"
    CaseEngine(nov).run(date.fromisoformat(k["date"]) - date.resolution)
    assert nov.get("case", cid).status == "Promised"


def test_manual_entry_needs_a_source_message(nov):
    cid, _ = thread_for(nov, "EN19")
    with pytest.raises(WriteRefused) as e:
        enter_candidate(nov, REVIEWER, cid, "firm promise", [], 100, "2026-11-25")
    assert e.value.control == "C6"


# ===================================================== FR-15, NFR-02, NFR-05 (owner authority)

@pytest.mark.parametrize("action", ["decision", "flag", "approve", "sent", "end_lease"])
def test_nfr05_reviewer_cannot_take_owner_actions_and_attempt_is_logged(nov, action):
    nov.write(Actor("E5"), "flag", "F1", "Open", {"case_id": "C-L001-2026-11", "reason": "x", "source_links": ["L001"]})
    nov.write(Actor("E6"), "draft", "DR1", "Draft", {"case_id": "C-L001-2026-11", "text": "hola"})
    calls = {
        "decision": lambda u: record_decision(nov, u, "C-L001-2026-11", "grace", when="2026-12-05"),
        "flag": lambda u: resolve_flag(nov, u, "F1", "ok"),
        "approve": lambda u: approve_draft(nov, u, "DR1"),
        "sent": lambda u: mark_sent(nov, u, "DR1"),
        "end_lease": lambda u: end_lease(nov, u, "L001"),
    }
    before = len(nov.audit())
    with pytest.raises(NotAllowed):
        calls[action](REVIEWER)
    last = nov.audit()[-1]
    assert len(nov.audit()) == before + 1
    assert (last["outcome"], last["control"], last["actor"]) == ("Refused", "C4", "E8/reviewer:reviewer")


def test_fr15_owner_decides_and_closes(nov):
    cid = next(i.case_id for i in daily_list(nov, AS_OF) if i.state == "Late")
    record_decision(nov, OWNER, cid, "close", note="written off after move-out")
    CaseEngine(nov).run(AS_OF)
    assert nov.get("case", cid).status == "Closed"
    assert any(e["rtype"] == "decision" for e in case_history(nov, cid))


def test_fr15_owner_payment_plan_sets_follow_up(nov):
    cid = next(i.case_id for i in daily_list(nov, AS_OF) if i.state == "Late")
    record_decision(nov, OWNER, cid, "payment plan", amount=500, when="2026-12-10")
    CaseEngine(nov).run(AS_OF)
    case = nov.get("case", cid)
    assert case.status == "Promised" and case.body["follow_up_date"] == "2026-12-10"


def test_owner_edit_of_draft_is_recorded(nov):
    balance = nov.get("case", "C-L001-2026-11").body["balance"]     # a draft cites its balance (R8)
    nov.write(Actor("E6"), "draft", "DR1", "Draft", {"case_id": "C-L001-2026-11", "text": "Hola",
                                                    "cited_balance": balance})
    approve_draft(nov, OWNER, "DR1", edited_text="Hola, buenos días")
    d = nov.get("draft", "DR1")
    assert d.status == "Approved" and d.body["edited"] and d.body["original_text"] == "Hola"
    mark_sent(nov, OWNER, "DR1")
    assert nov.get("draft", "DR1").status == "Sent"


# ===================================================== the screen itself (smoke test)

def test_workbench_screen_runs_and_refuses_reviewer(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    next(b for b in at.sidebar.button if "Load demo data" in b.label).click().run()
    assert not at.exception
    assert any("Daily follow-up list" in s.value for s in at.subheader)

    at.sidebar.radio[0].set_value("reviewer").run()
    next(b for b in at.button if b.label == "Record decision (owner)").click().run()
    assert any("Refused" in e.value for e in at.error)


def test_screen_keeps_the_selected_case_when_a_run_changes_the_list(tmp_path, monkeypatch):
    """Found by hand: after running the engine on another date, the Case box jumped to the top of the
    daily list, so the screen showed a different case than the one being tested."""
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    next(b for b in at.sidebar.button if "Load demo data" in b.label).click().run()
    box = lambda: next(s for s in at.selectbox if s.label == "Case")
    box().set_value("C-L078-2026-11").run()
    next(s for s in at.selectbox if s.key == "m-type").set_value("firm promise")
    next(m for m in at.multiselect if m.key == "m-msgs").set_value(["SMS00032"])
    next(n for n in at.number_input if n.key == "m-amt").set_value(2075.0)
    next(t for t in at.text_input if t.key == "m-date").set_value("2026-11-25")
    next(b for b in at.button if b.label == "Save candidate").click().run()
    engine = lambda: next(b for b in at.sidebar.button if b.label.startswith("Run Case Engine")).click().run()
    at.sidebar.date_input[0].set_value(date(2026, 11, 24)).run()
    engine()
    assert (box().value, at.metric[0].value) == ("C-L078-2026-11", "Promised")
    at.sidebar.date_input[0].set_value(date(2026, 11, 30)).run()
    engine()            # the promise date passed unpaid: the owner's rule escalates it
    assert (box().value, at.metric[0].value) == ("C-L078-2026-11", "Escalated")


def test_screen_extraction_button_with_genai_down_warns_and_keeps_working(tmp_path, monkeypatch):
    """NFR-16 on the screen: with no key, pressing extract shows a warning; the list still shows."""
    testing = pytest.importorskip("streamlit.testing.v1")
    from rent_coordinator import llm
    monkeypatch.setattr(llm, "_load_dotenv", lambda: None)         # never read a real .env in tests
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    next(b for b in at.sidebar.button if "Load demo data" in b.label).click().run()
    next(b for b in at.sidebar.button if b.label.startswith("Extract from new texts")).click().run()
    assert not at.exception
    assert any("GenAI service unavailable" in w.value for w in at.sidebar.warning)
    assert any("Daily follow-up list: 20 cases" in s.value for s in at.subheader)


def test_screen_owner_approves_a_spanish_draft_and_reviewer_cannot(tmp_path, monkeypatch):
    """FR-12, FR-16 on the screen: the Spanish draft shows its English beside it; the reviewer's
    approval is refused and logged; the owner approves and marks it sent."""
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    next(b for b in at.sidebar.button if "Load demo data" in b.label).click().run()
    next(s for s in at.selectbox if s.label == "Case").set_value("C-L001-2026-11").run()   # Spanish, Late
    assert any(m.value.startswith("English: Hi") for m in at.caption)
    approve = lambda: next(b for b in at.button if b.label == "Approve (owner)").click().run()
    at.sidebar.radio[0].set_value("reviewer").run()
    approve()
    assert any("Refused" in e.value for e in at.error)
    at.sidebar.radio[0].set_value("owner").run()
    approve()
    next(b for b in at.button if b.label == "Mark sent (owner)").click().run()
    assert not at.exception
    assert any("· Sent" in m.value for m in at.markdown)


def test_screen_escapes_dollar_signs_in_flags_candidates_and_drafts(tmp_path, monkeypatch):
    """Streamlit reads text between two $ signs as math. On L062 the conflict flag ('$600 ... $525')
    rendered garbled. Every amount on the case view must show as written."""
    from .test_drafting import confirm_from_key
    from rent_coordinator.drafting import prepare_drafts
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    s = Store(str(tmp_path / "demo.db"))
    load_november(s)
    prepare_drafts(s, AS_OF)
    confirm_from_key(s, "EN02", "payment claim")
    CaseEngine(s).run(AS_OF)
    s.close()
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    next(sb for sb in at.selectbox if sb.label == "Case").set_value("C-L062-2026-11").run()
    assert not at.exception
    shown = [m.value for m in at.markdown] + [c.value for c in at.caption]
    assert any(r"\$600" in v and r"\$525" in v for v in shown)                # the conflict flag
    assert not [v for v in shown if "$" in v.replace(r"\$", "")]


def test_screen_shows_what_the_owner_decided_on_a_resolved_flag(tmp_path, monkeypatch):
    """Dec 5: the owner resolves flags on his own page; staff working the case in the workbench
    could see that a flag was Resolved, but not what he decided."""
    from .test_drafting import confirm_from_key
    from rent_coordinator.demo import OWNER
    from rent_coordinator.workbench import resolve_flag
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    s = Store(str(tmp_path / "demo.db"))
    load_november(s)
    confirm_from_key(s, "EN02", "payment claim")
    CaseEngine(s).run(AS_OF)
    flag = next(f for f in s.all("flag", status="Open") if f.body["case_id"] == "C-L062-2026-11")
    resolve_flag(s, OWNER, flag.rid, "Called her: the $75 was a bank fee. Accept $525.")
    s.close()
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    next(sb for sb in at.selectbox if sb.label == "Case").set_value("C-L062-2026-11").run()
    assert not at.exception
    assert any(c.value == r"Owner decided: Called her: the \$75 was a bank fee. Accept \$525." for c in at.caption)
