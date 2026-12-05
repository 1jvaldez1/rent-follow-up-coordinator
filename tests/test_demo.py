"""Demo order for the owner walkthrough (Dec 5).

On a fresh November 30 load, the owner view's Decide and Broken promises lists are empty: they
fill only after tenant texts are read, the candidates confirmed, and the Case Engine run. Two
ways to get there in a demo, both tested here:

1. The real path with no API key: the recorded Haiku replies (eval/recordings) stand in for the
   live service, staff confirms the candidates, the engine runs.
2. A shortcut: the hand-labeled candidates are entered through the normal manual-entry action,
   tagged as coming from the answer key so the audit log tells them apart from a person's entry.
"""

from datetime import date
from pathlib import Path

import pytest

from rent_coordinator.case_engine import CaseEngine
from rent_coordinator.demo import OWNER, REVIEWER, enter_labeled_candidates, load_november
from rent_coordinator.drafting import prepare_drafts
from rent_coordinator.owner_view import owner_day

ROOT = Path(__file__).resolve().parents[1]
AS_OF = date(2026, 11, 30)
RECORDING = ROOT / "eval" / "recordings" / "claude-haiku-5-5_extract-v2.json"


@pytest.fixture
def nov(store):
    load_november(store)
    prepare_drafts(store, AS_OF)
    return store


def test_fresh_load_leaves_the_owner_nothing_to_decide(nov):
    day = owner_day(nov, AS_OF)
    assert not day.decide and not day.broken_promises          # why the demo needs an order


def test_recorded_replies_fill_the_owner_view_with_no_key(nov, monkeypatch):
    """The scripted demo (README): LLM_PROVIDER=recorded, extract, confirm, run the engine."""
    from rent_coordinator.extraction import extract_pending
    from rent_coordinator.workbench import review_candidate
    monkeypatch.setenv("LLM_PROVIDER", "recorded")
    monkeypatch.setenv("LLM_RECORDING", str(RECORDING))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    rep = extract_pending(nov)
    assert not rep.outage and not rep.gated_off and rep.candidates
    for c in nov.all("candidate", status="Candidate"):
        review_candidate(nov, REVIEWER, c.rid, "confirm")
    CaseEngine(nov).run(AS_OF)
    day = owner_day(nov, AS_OF)
    assert day.decide and day.broken_promises
    assert "L066" in [l.lease_id for l in day.broken_promises]


def test_shortcut_enters_every_labeled_candidate_as_a_tagged_manual_entry(nov):
    n = enter_labeled_candidates(nov, REVIEWER)
    rows = (ROOT / "data" / "synthetic" / "answer_key_threads.csv").read_text(encoding="utf-8").strip().splitlines()[1:]
    assert n == len([r for r in rows if ",NONE," not in r]) == 62           # 62 labeled candidates (CH-27)
    entered = nov.all("candidate", status="Confirmed")
    assert len(entered) == n
    assert {c.body["source"] for c in entered} == {"demo answer key"}
    assert {c.body["entered_by"] for c in entered} == {REVIEWER.name}


def test_shortcut_twice_adds_nothing(nov):
    enter_labeled_candidates(nov, REVIEWER)
    assert enter_labeled_candidates(nov, REVIEWER) == 0


def test_shortcut_refuses_while_extracted_proposals_wait_for_review(nov, monkeypatch):
    """Found by Jonathan in the demo: Extract, then the shortcut, gave 4 to decide and 0 broken promises.
    The shortcut skipped what the model had proposed, and those 62 proposals stayed unconfirmed."""
    from rent_coordinator.demo import ReviewPending
    from rent_coordinator.extraction import extract_pending
    monkeypatch.setenv("LLM_PROVIDER", "recorded")
    monkeypatch.setenv("LLM_RECORDING", str(RECORDING))
    extract_pending(nov)
    before = len(nov.all("candidate"))
    with pytest.raises(ReviewPending) as e:
        enter_labeled_candidates(nov, OWNER)
    assert e.value.waiting == before == 62
    assert len(nov.all("candidate")) == before                  # nothing entered


def test_screen_demo_button_after_extract_says_what_to_do(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    monkeypatch.setenv("LLM_PROVIDER", "recorded")
    monkeypatch.setenv("LLM_RECORDING", str(RECORDING))
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    next(b for b in at.sidebar.button if "Load demo data" in b.label).click().run()
    next(b for b in at.sidebar.button if b.label.startswith("Extract from new texts")).click().run()
    next(b for b in at.sidebar.button if b.label.startswith("Demo: enter the labeled")).click().run()
    assert not at.exception
    assert any("62" in w.value and "Load demo data" in w.value for w in at.sidebar.warning)


def test_shortcut_then_engine_fills_decide_and_broken_promises(nov):
    enter_labeled_candidates(nov, OWNER)
    CaseEngine(nov).run(AS_OF)
    day = owner_day(nov, AS_OF)
    assert day.broken_promises and day.decide
    assert any(i["reason"] == "conflict" for l in day.decide for i in l.items)


def test_screen_demo_button(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    next(b for b in at.sidebar.button if "Load demo data" in b.label).click().run()
    next(b for b in at.sidebar.button if b.label.startswith("Demo: enter the labeled")).click().run()
    assert not at.exception
    next(b for b in at.sidebar.button if b.label.startswith("Run Case Engine")).click().run()
    assert not at.exception
    from rent_coordinator.store import Store
    s = Store(str(tmp_path / "demo.db"))
    assert owner_day(s, AS_OF).broken_promises


# ----------------------------------------------------- a database from before the late_after -> late_on rename

def _make_old_format_db(path):
    """A demo database as built before CH-17 renamed the case field late_after to late_on."""
    from rent_coordinator.store import Actor, Store
    s = Store(str(path))
    load_november(s)
    for c in s.all("case"):
        body = dict(c.body)
        body["late_after"] = body.pop("late_on")
        s.write(Actor("E5"), "case", c.rid, c.status, body)
    s.close()


def test_old_format_is_detected(tmp_path):
    from rent_coordinator.demo import outdated_data
    from rent_coordinator.store import Store
    fresh = Store(str(tmp_path / "new.db"))
    load_november(fresh)
    assert outdated_data(fresh) is None
    _make_old_format_db(tmp_path / "old.db")
    assert "older version" in outdated_data(Store(str(tmp_path / "old.db")))


def test_workbench_with_an_old_database_asks_for_a_reload_instead_of_crashing(tmp_path, monkeypatch):
    """Found by hand: KeyError: 'late_on' on a demo database built before the rename."""
    testing = pytest.importorskip("streamlit.testing.v1")
    _make_old_format_db(tmp_path / "demo.db")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    assert any("Load demo data" in w.value for w in at.warning)
    next(b for b in at.sidebar.button if "Load demo data" in b.label).click().run()   # the way out works
    assert not at.exception and not at.warning
    assert any("Daily follow-up list" in h.value for h in at.subheader)


def test_owner_page_with_an_old_database_asks_for_a_reload_instead_of_crashing(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    _make_old_format_db(tmp_path / "demo.db")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    at = testing.AppTest.from_file(str(ROOT / "app" / "owner_app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    assert any("staff workbench" in w.value for w in at.warning)


# ----------------------------------------------------- B9 demo tool: upload a payments CSV

DEMO_PAYMENTS = ROOT / "data" / "synthetic" / "demo_payments_2026-11-30.csv"


@pytest.fixture
def walkthrough(nov):
    """Nov 30 after the shortcut and a Case Engine run: the state the owner walkthrough starts from."""
    enter_labeled_candidates(nov, OWNER)
    CaseEngine(nov).run(AS_OF)
    prepare_drafts(nov, AS_OF)
    return nov


def test_uploaded_payments_update_the_cases_and_skip_repeats(walkthrough):
    from rent_coordinator.workbench import upload_payments
    s = walkthrough
    rep = upload_payments(s, DEMO_PAYMENTS.name, DEMO_PAYMENTS.read_bytes(), AS_OF)
    assert (rep.matched, rep.unmatched, rep.skipped_repeats) == (2, 0, 1)
    assert s.get("case", "C-L066-2026-11").status == "Closed"           # $1,750 in full
    assert s.get("case", "C-L062-2026-11").status == "Closed"           # the other $675
    assert s.get("payment", "ZL79001").body["source_file"] == DEMO_PAYMENTS.name
    stale = [d for d in s.all("draft") if d.body["case_id"] in ("C-L066-2026-11", "C-L062-2026-11")]
    assert not [d for d in stale if d.status in ("Draft", "Approved")]   # R8 ran with the upload


def test_upload_twice_adds_nothing(walkthrough):
    from rent_coordinator.workbench import upload_payments
    upload_payments(walkthrough, DEMO_PAYMENTS.name, DEMO_PAYMENTS.read_bytes(), AS_OF)
    again = upload_payments(walkthrough, DEMO_PAYMENTS.name, DEMO_PAYMENTS.read_bytes(), AS_OF)
    assert (again.matched, again.skipped_repeats) == (0, 3)


def test_upload_with_wrong_columns_is_refused_and_writes_nothing(walkthrough):
    from rent_coordinator.workbench import upload_payments
    before = len(walkthrough.audit())
    with pytest.raises(ValueError, match="sender_name"):
        upload_payments(walkthrough, "bank.csv", b"date,name,amount\n2026-11-30,Ashley Harris,1750\n", AS_OF)
    assert len(walkthrough.audit()) == before


def test_upload_saved_by_excel_with_a_byte_order_mark(walkthrough):
    from rent_coordinator.workbench import upload_payments
    rep = upload_payments(walkthrough, "excel.csv", b"\xef\xbb\xbf" + DEMO_PAYMENTS.read_bytes(), AS_OF)
    assert rep.matched == 2


def test_screen_has_the_payments_upload(tmp_path, monkeypatch):
    """Streamlit's test runner cannot attach a file, so the upload itself is tested through
    workbench.upload_payments (above) and checked by hand on the screen."""
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    at = testing.AppTest.from_file(str(ROOT / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    next(b for b in at.sidebar.button if "Load demo data" in b.label).click().run()
    button = next(b for b in at.sidebar.button if b.label == "Import payments")
    assert button.disabled                                           # nothing chosen yet
    assert not at.exception
