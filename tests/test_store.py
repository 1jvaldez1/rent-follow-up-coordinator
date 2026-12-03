"""B2 acceptance tests: the store's write rules and the audit log.

Done when (Assignment 2, Section 8.2): forbidden writes for C1, C2, C3 and C6 are
refused, and every write produces one audit event (NFR-03, NFR-04, NFR-13).
Each test attempts the action a control forbids, as the design says it should be tested.
"""

import sqlite3
from datetime import datetime

import pytest

from rent_coordinator.store import Actor, Store, User, WriteRefused

OWNER = User("owner", "owner")
REVIEWER = User("rev", "reviewer")
E1, E2, E5, E6 = Actor("E1"), Actor("E2"), Actor("E5"), Actor("E6")
E8_OWNER, E8_REVIEWER = Actor("E8", OWNER), Actor("E8", REVIEWER)

CANDIDATE = {"case_id": "C-L001-2026-11", "type": "firm promise", "amount": 650,
             "date": "2026-11-20", "message_ids": ["M001"]}


@pytest.fixture
def store():
    return Store(clock=lambda: datetime(2026, 11, 30, 9, 0))


def refused(store, actor, rtype, rid, status, body, control):
    before = len(store.audit())
    with pytest.raises(WriteRefused) as exc:
        store.write(actor, rtype, rid, status, body)
    assert exc.value.control == control
    events = store.audit()
    assert len(events) == before + 1, "a refused write must leave exactly one audit event"
    assert events[-1]["outcome"] == "Refused" and events[-1]["control"] == control
    assert store.get(rtype, rid) is None or store.get(rtype, rid).status != status


# ---------------------------------------------------------------- C1
@pytest.mark.parametrize("actor", [E2, E6, E8_OWNER, E8_REVIEWER])
def test_c1_only_case_engine_writes_cases(store, actor):
    refused(store, actor, "case", "C-L001-2026-11", "Closed", {"balance": 0, "allocations": []}, "C1")


def test_c1_case_engine_may_write_case(store):
    rec = store.write(E5, "case", "C-L001-2026-11", "Late", {"balance": 1300, "allocations": []})
    assert rec.status == "Late"


def test_c1_case_engine_cannot_confirm_candidates(store):
    store.write(E6, "candidate", "K1", "Candidate", CANDIDATE)
    with pytest.raises(WriteRefused):
        store.write(E5, "candidate", "K1", "Confirmed", CANDIDATE)


# ---------------------------------------------------------------- C2
@pytest.mark.parametrize("status", ["Confirmed", "Corrected", "Rejected"])
def test_c2_extraction_writes_candidates_only(store, status):
    refused(store, E6, "candidate", "K1", status, CANDIDATE, "C2")


def test_c2_extraction_cannot_approve_draft(store):
    refused(store, E6, "draft", "D1", "Approved", {"case_id": "C1", "text": "..."}, "C2")


def test_c2_lease_intake_writes_candidate_terms_only(store):
    term = {"lease_id": "L001", "term": "rent", "value": 1300, "source": {"file": "leases/L001.txt", "field": "2. RENT"}}
    refused(store, E1, "rent_term", "L001:rent", "Confirmed", term, "C2")
    assert store.write(E1, "rent_term", "L001:rent", "Candidate", term).status == "Candidate"


# ---------------------------------------------------------------- C3
def test_c3_review_status_needs_a_user(store):
    store.write(E6, "candidate", "K1", "Candidate", CANDIDATE)
    refused(store, Actor("E8"), "candidate", "K1", "Confirmed", CANDIDATE, "C3")


def test_c3_reviewer_confirms_and_correction_keeps_prior_value(store):
    store.write(E6, "candidate", "K1", "Candidate", CANDIDATE)
    corrected = dict(CANDIDATE, amount=600)
    store.write(E8_REVIEWER, "candidate", "K1", "Corrected", corrected)
    history = store.history("candidate", "K1")
    assert [h.status for h in history] == ["Candidate", "Corrected"]
    assert history[0].body["amount"] == 650 and history[1].body["amount"] == 600


def test_c3_correction_needs_existing_record(store):
    refused(store, E8_REVIEWER, "candidate", "K9", "Corrected", CANDIDATE, "C3")


# ---------------------------------------------------------------- C4
@pytest.mark.parametrize("rtype,status,body", [
    ("draft", "Approved", {"case_id": "C1", "text": "..."}),
    ("draft", "Sent", {"case_id": "C1", "text": "..."}),
    ("decision", "Recorded", {"case_id": "C1", "type": "grace"}),
    ("flag", "Resolved", {"case_id": "C1", "source_links": ["M1"]}),
    ("lease", "Ended", {"unit_id": "U001"}),
])
def test_c4_owner_only_actions_refuse_reviewer(store, rtype, status, body):
    refused(store, E8_REVIEWER, rtype, "X1", status, body, "C4")
    assert store.write(E8_OWNER, rtype, "X1", status, body).status == status


# ---------------------------------------------------------------- C6
@pytest.mark.parametrize("actor,rtype,status,body", [
    (E1, "rent_term", "Candidate", {"lease_id": "L001", "term": "rent", "value": 1300}),
    (E6, "candidate", "Candidate", dict(CANDIDATE, message_ids=[])),
    (E5, "flag", "Open", {"case_id": "C1", "reason": "broken promises"}),
    (E5, "case", "Partial", {"balance": 500, "allocations": [{"amount": 800}]}),
    (E2, "payment", "Matched", {"lease_id": "L001", "amount": 800}),
])
def test_c6_records_without_source_are_refused(store, actor, rtype, status, body):
    refused(store, actor, rtype, "R1", status, body, "C6")


# ---------------------------------------------------------------- C10 / NFR-13
def test_every_accepted_write_has_one_audit_event(store):
    store.write(E5, "case", "C1", "Late", {"balance": 1300, "allocations": []})
    store.write(E5, "case", "C1", "Partial",
                {"balance": 500, "allocations": [{"payment_id": "ZL1", "amount": 800}]})
    events = store.audit("case", "C1")
    assert [e["outcome"] for e in events] == ["Accepted", "Accepted"]
    assert [e["action"] for e in events] == ["create", "update"]
    assert '"Late"' in events[1]["prior"] and '"Partial"' in events[1]["new"]


def test_audit_log_is_append_only(store):
    store.write(E5, "case", "C1", "Late", {"balance": 1300, "allocations": []})
    with pytest.raises(sqlite3.IntegrityError):
        store.db.execute("UPDATE audit_events SET outcome='Refused'")
    with pytest.raises(sqlite3.IntegrityError):
        store.db.execute("DELETE FROM audit_events")
    with pytest.raises(sqlite3.IntegrityError):
        store.db.execute("DELETE FROM record_versions")


def test_unknown_status_is_refused(store):
    refused(store, E5, "case", "C1", "Paid", {"balance": 0, "allocations": []}, "SCHEMA")


def test_store_opened_on_one_thread_can_be_closed_on_another(tmp_path):
    """Found on Windows: Streamlit ran redraws on different threads, so closing the session's
    connection before a reset failed. The workbench opens its store with any_thread=True."""
    import threading
    db = tmp_path / "t.db"
    holder = {}
    t = threading.Thread(target=lambda: holder.setdefault("s", Store(str(db), any_thread=True)))
    t.start(); t.join()
    holder["s"].write(E5, "case", "C1", "Late", {"balance": 1, "allocations": []})   # used here
    holder["s"].close()                                                             # closed here
    db.unlink()                                                                      # file released
    assert not db.exists()


def test_default_store_still_refuses_cross_thread_use(tmp_path):
    import threading
    holder = {}
    t = threading.Thread(target=lambda: holder.setdefault("s", Store(str(tmp_path / "u.db"))))
    t.start(); t.join()
    with pytest.raises(sqlite3.ProgrammingError):
        holder["s"].close()
