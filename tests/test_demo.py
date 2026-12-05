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


def test_shortcut_skips_what_extraction_already_proposed(nov, monkeypatch):
    from rent_coordinator.extraction import extract_pending
    monkeypatch.setenv("LLM_PROVIDER", "recorded")
    monkeypatch.setenv("LLM_RECORDING", str(RECORDING))
    extract_pending(nov)
    proposed = len(nov.all("candidate"))
    added = enter_labeled_candidates(nov, REVIEWER)
    assert 0 < added < 64 and len(nov.all("candidate")) == proposed + added
    k = lambda c: (c.body["case_id"], c.body["type"], tuple(c.body["message_ids"]), c.body.get("amount"), c.body.get("date"))
    from_genai = {k(c) for c in nov.all("candidate") if c.body.get("source") == "genai"}
    from_key = [k(c) for c in nov.all("candidate") if c.body.get("source") == "demo answer key"]
    assert from_genai and not from_genai & set(from_key)         # nothing the model proposed is entered again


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
