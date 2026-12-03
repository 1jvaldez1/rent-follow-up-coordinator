"""B3 acceptance tests: E2 Payment Intake and E5 Case Engine.

Done when (Assignment 2, Section 8.2): FR-03, FR-04, FR-10 and FR-17 tests match the
answer key. The first group runs the whole November data set and compares every case
and every payment with data/synthetic/answer_key_*.csv. The second group tests each rule
on a small hand-built lease.
"""

import csv
from datetime import date

import pytest

from pathlib import Path

from rent_coordinator.case_engine import CaseEngine, Settings
from rent_coordinator.payment_intake import enter_cash, import_zelle, match_by_hand
from rent_coordinator.rent_roll import load_rent_roll
from rent_coordinator.store import Actor, User

DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic"
OWNER = User("owner", "owner")
REVIEWER = User("rev", "reviewer")

AS_OF = date(2026, 11, 30)


def key(name):
    with (DATA / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def november(store):
    load_rent_roll(store, DATA, REVIEWER, OWNER)
    reports = {
        "zelle": import_zelle(store, DATA / "payments_zelle_2026-11.csv"),
        "cash": enter_cash(store, OWNER, DATA / "cash_entries_2026-11.csv"),
    }
    CaseEngine(store).run(AS_OF)
    return store, reports


# ===================================================== against the answer key

def test_fr04_every_case_matches_the_answer_key(november):
    """FR-04, FR-03: one case per current lease, with the expected state, paid amount and balance."""
    store, _ = november
    mismatches = []
    for k in key("answer_key_cases.csv"):
        cid = f"C-{k['lease_id']}-2026-11"
        case = store.get("case", cid)
        if k["expected_state"] == "NO_CASE":
            if case is not None:
                mismatches.append(f"{cid}: expected no case")
            continue
        if case is None:
            mismatches.append(f"{cid}: missing"); continue
        got = (case.status, case.body["paid"], case.body["balance"])
        want = (k["expected_state"], float(k["expected_paid"]), float(k["expected_balance"]))
        if got != want:
            mismatches.append(f"{cid} ({k['scenario']}): got {got}, want {want}")
    assert not mismatches, "\n".join(mismatches)


def test_fr03_every_payment_matches_the_answer_key(november):
    store, _ = november
    mismatches = []
    for k in key("answer_key_payments.csv"):
        if k["source"] == "zelle_reexport" or k["expected_status"] == "Reversal":
            continue  # repeats are tested below; reversal rows mark their original
        p = store.get("payment", k["txn_id"])
        got = (p.status, p.body.get("lease_id") or "") if p else None
        if got != (k["expected_status"], k["expected_lease_id"]):
            mismatches.append(f"{k['txn_id']}: got {got}, want {(k['expected_status'], k['expected_lease_id'])}")
    assert not mismatches, "\n".join(mismatches)


def test_fr03_excess_goes_to_manual_queue(november):
    store, _ = november
    excess = {q.body["lease_id"]: q.body["amount"] for q in store.all("queue_item") if q.body["kind"] == "excess_payment"}
    expected = {k["lease_id"]: float(k["note"].split()[1]) for k in key("answer_key_cases.csv") if k["scenario"] == "overpaid"}
    assert excess == expected


def test_unknown_senders_are_held_not_guessed(november):
    store, _ = november
    unmatched = store.all("payment", status="Unmatched")
    assert len(unmatched) == 2
    assert all(p.body["lease_id"] is None for p in unmatched)
    assert len([q for q in store.all("queue_item") if q.body["kind"] == "unmatched_payment"]) == 2


def test_fr17_repeat_import_adds_nothing(november):
    store, _ = november
    before = {(p.rid, p.status, p.version) for p in store.all("payment")}
    report = import_zelle(store, DATA / "payments_zelle_2026-11_reexport.csv")
    again = import_zelle(store, DATA / "payments_zelle_2026-11.csv")
    assert report.skipped_repeats == 6 and report.matched == 0
    assert again.matched == 0 and again.unmatched == 0
    assert {(p.rid, p.status, p.version) for p in store.all("payment")} == before
    skips = [e for e in store.audit("payment") if e["control"] == "R10"]
    assert len(skips) >= 6, "every skipped repeat is logged (R10)"


def test_engine_is_idempotent(november):
    store, _ = november
    events = len(store.audit())
    assert CaseEngine(store).run(AS_OF)["cases_written"] == 0
    assert len(store.audit()) == events


def test_paid_late_cases_were_late_before_payment(store):
    """The answer key notes these were Late before the payment arrived: run the engine on an earlier date."""
    load_rent_roll(store, DATA, REVIEWER, OWNER)
    import_zelle(store, DATA / "payments_zelle_2026-11.csv")
    late = [k for k in key("answer_key_cases.csv") if k["scenario"] == "paid_late"]
    pays = {p.body["lease_id"]: p.body["date"] for p in store.all("payment", status="Matched")}
    for k in late:
        day_before = date.fromisoformat(pays[k["lease_id"]]) - date.resolution
        CaseEngine(store).run(day_before)
        assert store.get("case", f"C-{k['lease_id']}-2026-11").status == "Late", k["lease_id"]


def test_hand_match_attaches_payment_and_closes_case(november):
    store, _ = november
    p = store.all("payment", status="Unmatched")[0]
    true_lease = next(k["note"].split()[-1] for k in key("answer_key_payments.csv") if k["txn_id"] == p.rid)
    match_by_hand(store, REVIEWER, p.rid, true_lease)
    CaseEngine(store).run(AS_OF)
    assert store.get("case", f"C-{true_lease}-2026-11").status == "Closed"


# ===================================================== rule by rule, small leases

def one_lease(store, lid="L900", rent=1200, due_day=1, grace=5, start="2026-09-01", end="2027-08-31"):
    e1, e8 = Actor("E1"), Actor("E8", REVIEWER)
    store.write(e1, "lease", lid, "Current", {"unit_id": "U900", "payers": ["Pat Tenant"]})
    for term, value in [("rent", rent), ("due_day", due_day), ("grace_days", grace), ("late_fee", 50),
                        ("start_date", start), ("end_date", end)]:
        body = {"lease_id": lid, "term": term, "value": value, "source": {"file": "x", "field": "y"}}
        store.write(e1, "rent_term", f"{lid}:{term}", "Candidate", body)
        store.write(e8, "rent_term", f"{lid}:{term}", "Confirmed", body)


def pay(store, pid, day, amount, lid="L900"):
    store.write(Actor("E2"), "payment", pid, "Matched", {"payment_id": pid, "source_file": "t", "source_row": pid,
                                                        "date": day, "amount": amount, "lease_id": lid})


def promise(store, kid, cid, amount, day, made_on, status="Confirmed", kind="firm promise"):
    body = {"case_id": cid, "type": kind, "amount": amount, "date": day, "made_on": made_on, "message_ids": ["M1"]}
    store.write(Actor("E6"), "candidate", kid, "Candidate", body)
    store.write(Actor("E8", REVIEWER), "candidate", kid, status, body)


def test_r1_no_case_until_terms_confirmed(store):
    store.write(Actor("E1"), "lease", "L901", "Current", {"payers": []})
    store.write(Actor("E1"), "rent_term", "L901:rent", "Candidate",
                {"lease_id": "L901", "term": "rent", "value": 900, "source": {"file": "x"}})
    CaseEngine(store).run(AS_OF)
    assert store.all("case") == []


def test_r1_due_then_late(store):
    one_lease(store)
    CaseEngine(store).run(date(2026, 11, 3))
    assert store.get("case", "C-L900-2026-11").status == "Due"
    CaseEngine(store).run(date(2026, 11, 7))
    assert store.get("case", "C-L900-2026-11").status == "Late"


def test_r2_oldest_period_first_and_carry_forward(store):
    one_lease(store)
    pay(store, "P1", "2026-12-03", 1800)       # covers November fully, 600 to December
    CaseEngine(store).run(date(2026, 12, 10))
    nov, dec = store.get("case", "C-L900-2026-11"), store.get("case", "C-L900-2026-12")
    assert (nov.status, nov.body["balance"]) == ("Closed", 0)
    assert (dec.status, dec.body["balance"]) == ("Partial", 600)


def test_r3_reversal_reopens_closed_case(store):
    one_lease(store)
    pay(store, "P1", "2026-11-01", 1200)
    CaseEngine(store).run(AS_OF)
    assert store.get("case", "C-L900-2026-11").status == "Closed"
    p = store.get("payment", "P1")
    store.write(Actor("E2"), "payment", "P1", "Reversed", dict(p.body, reversed_by="P2"))
    CaseEngine(store).run(AS_OF)
    assert store.get("case", "C-L900-2026-11").status == "Late"


def test_r4_only_confirmed_promise_sets_follow_up(store):
    one_lease(store)
    body = {"case_id": "C-L900-2026-11", "type": "firm promise", "amount": 1200, "date": "2026-11-20",
            "made_on": "2026-11-10", "message_ids": ["M1"]}
    store.write(Actor("E6"), "candidate", "K1", "Candidate", body)     # unconfirmed: ignored
    CaseEngine(store).run(date(2026, 11, 12))
    assert store.get("case", "C-L900-2026-11").status == "Late"
    promise(store, "K2", "C-L900-2026-11", 1200, "2026-11-20", "2026-11-10")
    CaseEngine(store).run(date(2026, 11, 12))
    case = store.get("case", "C-L900-2026-11")
    assert case.status == "Promised" and case.body["follow_up_date"] == "2026-11-20"


def test_r4_newer_promise_supersedes_older(store):
    one_lease(store)
    promise(store, "K1", "C-L900-2026-11", 1200, "2026-11-15", "2026-11-08")
    promise(store, "K2", "C-L900-2026-11", 1200, "2026-11-25", "2026-11-14")
    CaseEngine(store).run(date(2026, 11, 16))
    assert store.get("candidate", "K1").status == "Superseded"
    assert store.get("case", "C-L900-2026-11").body["follow_up_date"] == "2026-11-25"


def test_fr10_partial_payment_against_promise(store):
    """The FR-10 example: $600 promised, $300 paid by the date -> Promise broken, $300 still expected."""
    one_lease(store, rent=1200)
    promise(store, "K1", "C-L900-2026-11", 600, "2026-11-20", "2026-11-10")
    pay(store, "P1", "2026-11-18", 300)
    CaseEngine(store).run(date(2026, 11, 19))
    case = store.get("case", "C-L900-2026-11")
    assert (case.status, case.body["still_expected"]) == ("Promised", 300)
    CaseEngine(store).run(date(2026, 11, 21))
    assert store.get("case", "C-L900-2026-11").status == "Promise broken"


def test_r5_kept_promise_for_half_leaves_partial(store):
    """Scenario S5: half the rent promised and paid on time -> Partial, not broken."""
    one_lease(store, rent=1200)
    promise(store, "K1", "C-L900-2026-11", 600, "2026-11-20", "2026-11-10")
    pay(store, "P1", "2026-11-20", 600)
    CaseEngine(store).run(date(2026, 11, 21))
    case = store.get("case", "C-L900-2026-11")
    assert (case.status, case.body["balance"]) == ("Partial", 600)


def test_r6_unclear_promise_creates_clarifying_action_and_no_date(store):
    one_lease(store)
    promise(store, "K1", "C-L900-2026-11", None, None, "2026-11-10", kind="unclear promise")
    CaseEngine(store).run(date(2026, 11, 12))
    assert store.get("case", "C-L900-2026-11").status == "Late"
    assert store.get("queue_item", "Q-clarify-K1").body["kind"] == "clarifying_question"


def test_r7_days_overdue_raises_flag_and_escalates(store):
    one_lease(store)
    CaseEngine(store, Settings(days_overdue_threshold=30)).run(date(2026, 12, 2))
    assert store.get("case", "C-L900-2026-11").status == "Escalated"
    flag = store.get("flag", "F-C-L900-2026-11-days_overdue")
    assert flag.status == "Open" and flag.body["source_links"]


def test_r7_owner_decision_moves_escalated_to_promised_or_closed(store):
    one_lease(store)
    CaseEngine(store).run(date(2026, 12, 2))
    store.write(Actor("E8", OWNER), "decision", "D1", "Recorded",
                {"case_id": "C-L900-2026-11", "type": "payment plan", "amount": 1200, "date": "2026-12-15",
                 "time": "2026-12-02T10:00"})
    CaseEngine(store).run(date(2026, 12, 3))
    assert store.get("case", "C-L900-2026-11").status == "Promised"
    store.write(Actor("E8", OWNER), "decision", "D2", "Recorded",
                {"case_id": "C-L900-2026-11", "type": "close", "time": "2026-12-04T10:00"})
    CaseEngine(store).run(date(2026, 12, 5))
    assert store.get("case", "C-L900-2026-11").status == "Closed"


def test_r7_two_broken_promises_escalate(store):
    one_lease(store)
    promise(store, "K1", "C-L900-2026-11", 1200, "2026-11-10", "2026-11-07")
    CaseEngine(store).run(date(2026, 11, 11))
    assert store.get("case", "C-L900-2026-11").status == "Promise broken"
    promise(store, "K2", "C-L900-2026-11", 1200, "2026-11-15", "2026-11-12")
    CaseEngine(store).run(date(2026, 11, 13))
    assert store.get("case", "C-L900-2026-11").status == "Promised"
    CaseEngine(store).run(date(2026, 11, 16))
    assert store.get("case", "C-L900-2026-11").status == "Escalated"
    assert store.get("flag", "F-C-L900-2026-11-broken_promises") is not None


def test_ambiguous_sender_is_not_guessed(store, tmp_path):
    one_lease(store, "L900")
    one_lease(store, "L901")       # same registered payer on two leases
    f = tmp_path / "z.csv"
    f.write_text("txn_id,date,sender_name,amount,type,ref_txn_id,memo\nZ1,2026-11-01,Pat Tenant,1200.00,ZELLE_IN,,rent\n")
    import_zelle(store, f)
    p = store.get("payment", "Z1")
    assert p.status == "Unmatched" and p.body["unmatched_reason"] == "sender registered on several leases"


# ===================================================== defects found by hand in the workbench (2026-12-02)

def test_same_broken_promise_counts_once_when_dates_move_back_and_forth(store):
    """Found by hand: running the engine on Nov 30, then Nov 24, then Nov 26 counted the same
    broken promise twice and escalated the case. One promise broken is one, however often it is seen."""
    one_lease(store)
    promise(store, "K1", "C-L900-2026-11", 1200, "2026-11-25", "2026-11-06")
    for day in (30, 24, 26, 30, 26):
        CaseEngine(store).run(date(2026, 11, day))
    case = store.get("case", "C-L900-2026-11")
    assert case.status == "Promise broken"
    assert case.body["broken_promises"] == ["K1"]


def test_escalated_case_keeps_its_follow_up_details_on_rerun(store):
    """Found by hand: after escalation, the next run dropped the follow-up date."""
    one_lease(store)
    promise(store, "K1", "C-L900-2026-11", 1200, "2026-11-10", "2026-11-07")
    CaseEngine(store).run(date(2026, 11, 11))
    promise(store, "K2", "C-L900-2026-11", 1200, "2026-11-15", "2026-11-12")
    CaseEngine(store).run(date(2026, 11, 16))
    assert store.get("case", "C-L900-2026-11").status == "Escalated"
    CaseEngine(store).run(date(2026, 11, 16))
    case = store.get("case", "C-L900-2026-11")
    assert case.status == "Escalated" and case.body["follow_up_date"] == "2026-11-15"
    assert case.body["broken_promises"] == ["K1", "K2"]
