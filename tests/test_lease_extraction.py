"""B6: GenAI lease extraction (E1; FR-01, FR-02, NFR-14, NFR-15; controls C2, C3, C6, C7, C8, C11).

Offline: a fake client returns hand-written replies, as a model would. No network, no key.
"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

import pytest

from rent_coordinator.demo import DATA, OWNER, REVIEWER
from rent_coordinator.extraction import Gate
from rent_coordinator.lease_extraction import (GATE_SCOPE, PROMPT_VERSION, add_months, body_for_model, check_reply,
                                               extract_lease, lease_files, review_term, score)
from rent_coordinator.llm import LLMResult, LLMUnavailable
from rent_coordinator.rent_roll import confirmed_terms
from rent_coordinator.store import Actor, Store, WriteRefused

VARIED = DATA / "lease_scans"
LATE = "a late fee of $45.00 if the rent is not received by the 3rd of the month"


def _fixed(start_q, start, end_q=None, end=None, months=None):
    """The parts every scan on the owner's form shares: due on the 1st, late after the 3rd, $45."""
    return {"due_day": {"day": 1, "quote": "due on the 1st of each month"},
            "grace": {"days": None, "late_from_day": 4, "quote": "if the rent is not received by the 3rd of the month"},
            "late_fee": {"amount": 45, "percent_of_rent": None, "quote": "a late fee of $45.00"},
            "start_date": {"date": start, "quote": start_q},
            "end": {"date": end, "months": months, "quote": end_q}}


# Hand-written replies, the way the prompt asks the model to answer.
REPLIES = {
    "L085": {"rent": {"amount": 1450, "quote": "monthly installments of $1,450.00"},
             **_fixed("Term from 12/01/2026", "2026-12-01", "terminate on 11/30/2027", "2027-11-30")},
    "L086": {"rent": {"amount": 1100, "quote": "monthly installments of $1,100.00"},
             **_fixed("Term from Jan 1st 2027", "2027-01-01", "terminate on Dec 31st 2027", "2027-12-31")},
    "L089": {"rent": {"amount": 1525, "quote": "monthly installments of $1,525.00"},   # end date left blank
             **_fixed("Term from 12/01/2026", "2026-12-01", "leased for a period of 1 year", None, 12)},
    "L092": {"rent": {"amount": 1100, "quote": "the monthly rent is reduced to $1,100.00"},  # addendum
             **_fixed("Term from 12/15/2026", "2026-12-15", "terminate on 12/14/2027", "2027-12-14")},
    "L094": {"rent": {"amount": None, "quote": None},                                     # illegible
             **_fixed("Term from 12/01/2026", "2026-12-01", "terminate on 11/30/2027", "2027-11-30")},
}


class FakeClient:
    """Answers from REPLIES by a line only that lease's body has; records what was sent."""
    provider, model = "fake", "fake-model"

    def __init__(self, replies=None, fail=False):
        self.replies = replies or REPLIES
        self.fail = fail
        self.sent = []

    def complete_json(self, system, user, schema):
        self.sent.append(user)
        if self.fail:
            raise LLMUnavailable("no network")
        for lid, reply in self.replies.items():
            if _marker(lid) in user:
                return LLMResult(data=reply, provider=self.provider, model=self.model)
        raise AssertionError("no reply for this lease")


def _marker(lid):
    return {"L085": "$17,400.00", "L086": "$13,200.00", "L089": "$18,300.00",
            "L092": "$13,800.00", "L094": "$[illegible]"}[lid]


@pytest.fixture
def open_gate():
    g = Gate({})
    g.set("fake-model", PROMPT_VERSION, GATE_SCOPE, {"enabled": True})
    return g


def run(store, lid, client=None, gate=None):
    return extract_lease(store, client or FakeClient(), VARIED / f"{lid}.txt", f"lease_scans/{lid}.txt",
                         gate=gate, enforce_gate=gate is not None)


# ----------------------------------------------------------------------------- FR-01, FR-02, C2, C6

def test_lease_is_registered_and_every_term_is_a_candidate_with_its_quote(store):
    rep = run(store, "L085")
    assert rep.refused is None and rep.outage is None and not rep.problems
    lease = store.get("lease", "L085")
    assert lease.status == "Current" and lease.body["unit_id"] == "U081" and lease.body["tenant_id"] == "T085"
    text = (VARIED / "L085.txt").read_text(encoding="utf-8")
    for t, value in {"rent": 1450, "due_day": 1, "grace_days": 3, "late_fee": 45,
                     "start_date": "2026-12-01", "end_date": "2027-11-30"}.items():
        rec = store.get("rent_term", f"L085:{t}")
        assert rec.status == "Candidate" and rec.body["value"] == value                 # C2: proposals only
        assert rec.body["source"]["quote"] in text                                         # C6: traceable
        assert rec.body["model"] == "fake-model" and rec.body["prompt_version"] == PROMPT_VERSION
    assert confirmed_terms(store, "L085") is None                                          # R1: no case yet


def test_no_tenant_name_address_occupant_id_or_unit_is_sent_to_the_model(store):
    client = FakeClient()
    run(store, "L085", client)
    sent = client.sent[0]
    for secret in ("Marcus Bell", "4410 NW 21st Ter", "Lauderhill", "T085", "U081", "L085"):
        assert secret not in sent                                                          # NFR-01, C11
    assert "monthly installments of $1,450.00" in sent and "[TENANT]" in sent and "[ADDRESS]" in sent


def test_every_scan_keeps_its_terms_and_loses_every_name_and_address():
    import csv as _csv
    for p in sorted(VARIED.glob("L*.txt")):
        text = p.read_text(encoding="utf-8")
        body = body_for_model(text)
        name = text.split("Tenant: ", 1)[1].split(" (Tenant ID", 1)[0]
        assert name not in body and "Hollywood" not in body and "Lauderdale" not in body and "Lauderhill" not in body
        assert "monthly installments of $" in body and "not received by the 3rd" in body and "Term from" in body
        occupants = [ln for ln in text.splitlines() if ln[:3] in ("1. ", "2. ", "3. ", "4. ") and "  " in ln
                     and not ln.startswith(("1. Monthly",)) and "___" not in ln]
        for ln in occupants:
            assert ln.split("  ")[0][3:].strip() not in body


# ----------------------------------------------------------------------------- code does the arithmetic (CH-22)

def test_grace_from_the_late_day(store):
    run(store, "L085")
    assert store.get("rent_term", "L085:grace_days").body["value"] == 3                   # late from the 4th, due 1st


def test_a_blank_end_date_comes_from_the_lease_length(store):
    run(store, "L089")
    assert store.get("rent_term", "L089:end_date").body["value"] == "2027-11-30"          # 1 year from Dec 1


def test_an_addendum_sets_the_rent(store):
    run(store, "L092")
    assert store.get("rent_term", "L092:rent").body["value"] == 1100


def test_late_fee_as_a_percentage_of_rent():
    reply = {**REPLIES["L085"], "late_fee": {"amount": None, "percent_of_rent": 5, "quote": "5% of the rent"}}
    terms, _ = check_reply(reply, "monthly installments of $1,450.00 ... 5% of the rent ... " + LATE
                           + " due on the 1st of each month Term from 12/01/2026 terminate on 11/30/2027")
    assert terms["late_fee"][0] == 72.5


@pytest.mark.parametrize("start, months, end", [("2027-01-01", 12, "2027-12-31"), ("2027-07-01", 18, "2028-12-31"),
                                                ("2027-01-31", 1, "2027-02-27"), ("2027-03-01", 12, "2028-02-29")])
def test_add_months(start, months, end):
    from datetime import date
    assert add_months(date.fromisoformat(start), months).isoformat() == end


# ----------------------------------------------------------------------------- what is not stated is not invented

def test_an_illegible_rent_is_left_for_a_person(store):
    rep = run(store, "L094")
    assert "rent" not in rep.proposed and rep.problems["rent"] == "not stated"
    assert store.get("rent_term", "L094:rent") is None
    assert len(rep.proposed) == 5


def test_a_quote_not_in_the_lease_drops_that_term_only(store):
    bad = {**REPLIES["L085"], "rent": {"amount": 1500, "quote": "monthly installments of $1,500.00"}}
    rep = run(store, "L085", FakeClient({"L085": bad}))
    assert "rent" not in rep.proposed and "quote not found" in rep.problems["rent"]
    assert store.get("rent_term", "L085:rent") is None and len(rep.proposed) == 5


def test_a_malformed_reply_is_refused_whole_and_logged(store):
    rep = run(store, "L085", FakeClient({"L085": {"rent": {"amount": 1450}}}))
    assert rep.refused and rep.refused.startswith("format check")
    assert store.get("lease", "L085") is None and not store.all("rent_term")
    assert [e for e in store.audit() if e["control"] == "C7"]


def test_an_outage_writes_nothing(store):
    rep = run(store, "L085", FakeClient(fail=True))
    assert rep.outage and store.get("lease", "L085") is None


def test_a_registered_lease_is_never_overwritten(store):
    run(store, "L085")
    client = FakeClient()
    rep = run(store, "L085", client)
    assert rep.refused == "L085 is already registered" and client.sent == []


def test_the_gate_keeps_an_unevaluated_model_off(store, open_gate):
    assert run(store, "L085", gate=open_gate).refused is None                             # evaluated: runs
    closed = Gate({})
    rep = run(store, "L086", gate=closed)
    assert rep.gated_off and store.get("lease", "L086") is None                            # C8


# ----------------------------------------------------------------------------- review in the workbench (E8, C3)

def test_confirming_all_six_makes_the_terms_usable(store):
    run(store, "L085")
    for t in ("rent", "due_day", "grace_days", "late_fee", "start_date", "end_date"):
        review_term(store, REVIEWER, "L085", t, "confirm")
    assert confirmed_terms(store, "L085")["rent"] == 1450
    assert store.get("rent_term", "L085:rent").body["reviewed_by"] == REVIEWER.name


def test_a_correction_keeps_the_proposed_value(store):
    run(store, "L085")
    review_term(store, REVIEWER, "L085", "rent", "correct", "1500")
    rec = store.get("rent_term", "L085:rent")
    assert rec.status == "Corrected" and rec.body["value"] == 1500 and rec.body["prior_value"] == 1450


def test_a_missing_term_is_entered_by_hand(store):
    run(store, "L094")
    with pytest.raises(ValueError):
        review_term(store, REVIEWER, "L094", "rent", "confirm")                           # nothing to confirm
    review_term(store, OWNER, "L094", "rent", "enter", "1000")                            # read from the paper
    rec = store.get("rent_term", "L094:rent")
    assert rec.status == "Confirmed" and rec.body["value"] == 1000 and rec.body["source"]["field"] == "entered by hand"
    assert confirmed_terms(store, "L094") is None                                          # five still to confirm


def test_the_model_element_cannot_confirm(store):
    run(store, "L085")
    rec = store.get("rent_term", "L085:rent")
    with pytest.raises(WriteRefused):
        store.write(Actor("E1"), "rent_term", "L085:rent", "Confirmed", rec.body)       # C2/C3


# ----------------------------------------------------------------------------- evaluation (NFR-14)

def test_score_counts_each_field_against_the_answer_key():
    key = {r["lease_id"]: r for r in csv.DictReader((VARIED / "answer_key_leases.csv").open(encoding="utf-8"))}
    preds = {}
    for lid in ("L085", "L086", "L089", "L094"):
        terms, _ = check_reply(REPLIES[lid], body_for_model((VARIED / f"{lid}.txt").read_text(encoding="utf-8")))
        preds[lid] = {t: v for t, (v, _) in terms.items()}
    result = score(preds, {lid: key[lid] for lid in preds})
    assert result["rent"] == {"correct": 4, "total": 4, "accuracy": 1.0}
    assert result["end_date"]["correct"] == 4
    preds["L085"]["rent"] = 1500
    assert score(preds, {lid: key[lid] for lid in preds})["rent"]["correct"] == 3
    preds["L094"]["rent"] = 1000                           # a guess for an illegible rent: wrong
    assert score(preds, {lid: key[lid] for lid in preds})["rent"]["correct"] == 2


def test_lease_files_lists_the_scans():
    files = lease_files(DATA)
    assert [s for s, _ in files][:2] == ["lease_scans/L085.txt", "lease_scans/L086.txt"] and len(files) == 12


# ----------------------------------------------------------------------------- the workbench's Leases tab

def _recording(tmp_path):
    import json
    from rent_coordinator import llm
    from rent_coordinator.lease_extraction import SYSTEM
    body = body_for_model((VARIED / "L085.txt").read_text(encoding="utf-8"))
    path = tmp_path / "lease_rec.json"
    path.write_text(json.dumps({"model": "fake-model", "prompt_version": PROMPT_VERSION, "responses": {
        llm.request_key(SYSTEM, "Lease:\n\n" + body): {"data": REPLIES["L085"]}}}), encoding="utf-8")
    return path


def test_screen_extracts_reviews_and_registers_a_lease(tmp_path, monkeypatch, open_gate):
    testing = pytest.importorskip("streamlit.testing.v1")
    import rent_coordinator.lease_extraction as le
    from rent_coordinator.demo import load_november
    monkeypatch.setenv("RFC_DB", str(tmp_path / "demo.db"))
    monkeypatch.setenv("LLM_PROVIDER", "recorded")
    monkeypatch.setenv("LLM_LEASE_RECORDING", str(_recording(tmp_path)))
    monkeypatch.setattr(le.Gate, "load", classmethod(lambda cls, path=None: open_gate))
    s = Store(str(tmp_path / "demo.db"))
    load_november(s)
    s.close()
    root = Path(__file__).resolve().parents[1]
    at = testing.AppTest.from_file(str(root / "app" / "workbench_app.py"), default_timeout=60)
    at.run()
    at.selectbox(key="lease-file").set_value("lease_scans/L085.txt").run()
    at.button(key="lease-extract").click().run()
    assert not at.exception
    assert any("6 term(s) proposed" in m.value for m in at.success)
    for t in ("rent", "due_day", "grace_days", "late_fee", "start_date", "end_date"):
        at.button(key=f"lt-ok-L085-{t}").click().run()
    assert not at.exception
    assert any("All six terms confirmed" in m.value for m in at.success)
    s = Store(str(tmp_path / "demo.db"))
    assert confirmed_terms(s, "L085")["rent"] == 1450
    assert s.get("rent_term", "L085:rent").body["reviewed_by"] == "owner"


def test_a_name_spelled_differently_on_the_form_is_still_blanked():
    text = (VARIED / "L087.txt").read_text(encoding="utf-8").replace(
        "and Rosa Hernandez, referred to as TENANT", "and Rosa M. Hernández, referred to as TENANT")
    assert "Hernández" not in body_for_model(text)


# ----------------------------------------------------------------------------- recorded real runs (NFR-14)

ROOT = Path(__file__).resolve().parents[1]
LEASE_RECORDINGS = sorted((ROOT / "eval" / "recordings").glob("*_lease-*.json"))


@pytest.mark.parametrize("path", LEASE_RECORDINGS, ids=[p.stem for p in LEASE_RECORDINGS])
def test_recorded_lease_run_reproduces_its_saved_scores(path):
    """The model's recorded replies, replayed offline, give exactly the per-field scores saved with
    the run. Guards the reported NFR-14 numbers against any later change to the checks or scoring."""
    import json
    from rent_coordinator.llm import RecordedClient
    rec = json.loads(path.read_text(encoding="utf-8"))
    if rec["prompt_version"] != PROMPT_VERSION:
        pytest.skip("recording is for another lease prompt version")
    results = [json.loads(p.read_text(encoding="utf-8"))
               for p in (ROOT / "eval" / "results").glob(f"*_{rec['model']}_{rec['prompt_version']}.json")]
    results = [r for r in results if r.get("run_at") == rec.get("recorded_at")]
    if not results:
        pytest.skip("no saved result for this recording")
    saved = results[0]
    client = RecordedClient(path)
    keys = {"template": DATA / "rent_roll.csv", "scans": VARIED / "answer_key_leases.csv"}
    for name, run_set in saved["sets"].items():
        key = {r["lease_id"]: r for r in csv.DictReader(keys[name].open(encoding="utf-8"))}
        preds = {}
        for lid, row in key.items():
            rep = extract_lease(Store(), client, DATA / row["source_file"], row["source_file"],
                                enforce_gate=False, write=False)
            assert rep.outage is None, f"{lid}: {rep.outage}"
            preds[lid] = {t: v for t, (v, _) in rep.proposed.items()}
        assert score(preds, key) == run_set["fields"], name
