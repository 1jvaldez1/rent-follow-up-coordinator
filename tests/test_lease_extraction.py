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

VARIED = DATA / "leases_varied"


def term(**kw):
    return {**kw}


# Hand-written replies, the way the prompt asks the model to answer.
REPLIES = {
    "L085": {"rent": {"amount": 1450, "quote": "One Thousand Four Hundred Fifty Dollars ($1,450.00)"},
             "due_day": {"day": 1, "quote": "the first (1st) day of each calendar month"},
             "grace": {"days": 5, "late_from_day": None, "quote": "a grace period of five (5) days"},
             "late_fee": {"amount": 75, "percent_of_rent": None, "quote": "a late charge of Seventy-Five Dollars ($75.00)"},
             "start_date": {"date": "2026-12-01", "quote": "commences on December 1, 2026"},
             "end": {"date": "2027-11-30", "months": None, "quote": "terminates on November 30, 2027"}},
    "L086": {"rent": {"amount": 1100, "quote": "one thousand one hundred dollars per month"},
             "due_day": {"day": 5, "quote": "on or before the 5th day of each month"},
             "grace": {"days": None, "late_from_day": 11, "quote": "If rent is not paid by the end of the 10th day of the month, it is late"},
             "late_fee": {"amount": 50, "percent_of_rent": None, "quote": "A late fee of $50.00"},
             "start_date": {"date": "2027-01-01", "quote": "beginning January 1, 2027"},
             "end": {"date": None, "months": 12, "quote": "twelve (12) months"}},
    "L089": {"rent": {"amount": 1525, "quote": "$1,525.00"},
             "due_day": {"day": 1, "quote": "due on day 1 of each month"},
             "grace": {"days": None, "late_from_day": 4, "quote": "Rent not received before day 4 of the month is late"},
             "late_fee": {"amount": None, "percent_of_rent": None, "quote": None},
             "start_date": {"date": "2026-12-01", "quote": "begins on 2026-12-01"},
             "end": {"date": "2027-11-30", "months": None, "quote": "ends on 2027-11-30"}},
    "L091": {"rent": {"amount": 1600, "quote": "$1,600.00"},
             "due_day": {"day": 1, "quote": "due on day 1 of each month"},
             "grace": {"days": None, "late_from_day": 4, "quote": "Rent not received before day 4 of the month is late"},
             "late_fee": {"amount": None, "percent_of_rent": 5, "quote": "five percent (5%) of the monthly rent"},
             "start_date": {"date": "2027-02-01", "quote": "begins on 2027-02-01"},
             "end": {"date": "2028-01-31", "months": None, "quote": "ends on 2028-01-31"}},
}


class FakeClient:
    """Answers from REPLIES by the Lease ID it was given; records what was sent."""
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
    """A line of the lease body that identifies each test lease (cover lines are not sent)."""
    return {"L085": "commences on December 1, 2026", "L086": "one thousand one hundred dollars",
            "L089": "$1,525.00", "L091": "five percent (5%)"}[lid]


@pytest.fixture
def open_gate():
    g = Gate({})
    g.set("fake-model", PROMPT_VERSION, GATE_SCOPE, {"enabled": True})
    return g


def run(store, lid, client=None, gate=None):
    return extract_lease(store, client or FakeClient(), VARIED / f"{lid}.txt", f"leases_varied/{lid}.txt",
                         gate=gate, enforce_gate=gate is not None)


# ----------------------------------------------------------------------------- FR-01, FR-02, C2, C6

def test_lease_is_registered_and_every_term_is_a_candidate_with_its_quote(store):
    rep = run(store, "L085")
    assert rep.refused is None and rep.outage is None and not rep.problems
    lease = store.get("lease", "L085")
    assert lease.status == "Current" and lease.body["unit_id"] == "U081" and lease.body["tenant_id"] == "T085"
    text = (VARIED / "L085.txt").read_text(encoding="utf-8")
    for t, value in {"rent": 1450, "due_day": 1, "grace_days": 5, "late_fee": 75,
                     "start_date": "2026-12-01", "end_date": "2027-11-30"}.items():
        rec = store.get("rent_term", f"L085:{t}")
        assert rec.status == "Candidate" and rec.body["value"] == value                 # C2: proposals only
        assert rec.body["source"]["quote"] in text                                         # C6: traceable
        assert rec.body["model"] == "fake-model" and rec.body["prompt_version"] == PROMPT_VERSION
    assert confirmed_terms(store, "L085") is None                                          # R1: no case yet


def test_no_tenant_name_id_or_unit_is_sent_to_the_model(store):
    client = FakeClient()
    run(store, "L085", client)
    sent = client.sent[0]
    for secret in ("Marcus Bell", "T085", "U081", "L085"):
        assert secret not in sent                                                          # NFR-01, C11
    assert "One Thousand Four Hundred Fifty Dollars" in sent


# ----------------------------------------------------------------------------- code does the arithmetic (CH-22)

def test_grace_from_the_late_day_and_end_from_months(store):
    run(store, "L086")
    assert store.get("rent_term", "L086:grace_days").body["value"] == 6                   # late from 11, due 5
    assert store.get("rent_term", "L086:end_date").body["value"] == "2027-12-31"          # 12 months from Jan 1


def test_late_fee_as_a_percentage_of_rent(store):
    run(store, "L091")
    assert store.get("rent_term", "L091:late_fee").body["value"] == 80


@pytest.mark.parametrize("start, months, end", [("2027-01-01", 12, "2027-12-31"), ("2027-07-01", 18, "2028-12-31"),
                                                ("2027-01-31", 1, "2027-02-27"), ("2027-03-01", 12, "2028-02-29")])
def test_add_months(start, months, end):
    from datetime import date
    assert add_months(date.fromisoformat(start), months).isoformat() == end


# ----------------------------------------------------------------------------- what is not stated is not invented

def test_a_lease_with_no_late_fee_leaves_it_for_a_person(store):
    rep = run(store, "L089")
    assert "late_fee" not in rep.proposed and rep.problems["late_fee"] == "not stated"
    assert store.get("rent_term", "L089:late_fee") is None
    assert len(rep.proposed) == 5


def test_a_quote_not_in_the_lease_drops_that_term_only(store):
    bad = {**REPLIES["L085"], "rent": {"amount": 1500, "quote": "$1,500.00 per month"}}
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
    run(store, "L089")
    with pytest.raises(ValueError):
        review_term(store, REVIEWER, "L089", "late_fee", "confirm")                       # nothing to confirm
    review_term(store, OWNER, "L089", "late_fee", "enter", 0)
    rec = store.get("rent_term", "L089:late_fee")
    assert rec.status == "Confirmed" and rec.body["value"] == 0 and rec.body["source"]["field"] == "entered by hand"


def test_the_model_element_cannot_confirm(store):
    run(store, "L085")
    rec = store.get("rent_term", "L085:rent")
    with pytest.raises(WriteRefused):
        store.write(Actor("E1"), "rent_term", "L085:rent", "Confirmed", rec.body)       # C2/C3


# ----------------------------------------------------------------------------- evaluation (NFR-14)

def test_score_counts_each_field_against_the_answer_key():
    key = {r["lease_id"]: r for r in csv.DictReader((VARIED / "answer_key_leases.csv").open(encoding="utf-8"))}
    preds = {}
    for lid in ("L085", "L086", "L089", "L091"):
        terms, _ = check_reply(REPLIES[lid], body_for_model((VARIED / f"{lid}.txt").read_text(encoding="utf-8")))
        preds[lid] = {t: v for t, (v, _) in terms.items()}
    result = score(preds, {lid: key[lid] for lid in preds})
    assert result["rent"] == {"correct": 4, "total": 4, "accuracy": 1.0}
    assert result["late_fee"]["correct"] == 4                                              # L089: blank = blank
    preds["L085"]["rent"] = 1500
    assert score(preds, {lid: key[lid] for lid in preds})["rent"]["correct"] == 3
    preds["L089"]["late_fee"] = 50                         # a late fee the lease does not state: wrong
    assert score(preds, {lid: key[lid] for lid in preds})["late_fee"]["correct"] == 3


def test_lease_files_lists_the_varied_set():
    files = lease_files(DATA)
    assert [s for s, _ in files][:2] == ["leases_varied/L085.txt", "leases_varied/L086.txt"] and len(files) == 12
