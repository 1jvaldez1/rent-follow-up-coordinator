"""B4 acceptance tests: E3 Message Intake.

Done when (Assignment 2, Section 8.2): FR-05 and FR-17 tests pass; unknown numbers are held.
"""

import csv
import shutil
from pathlib import Path

import pytest

from rent_coordinator.message_intake import (NotCompanyPhoneExport, add_call_notes, attach_by_hand,
                                             import_messages, thread)
from rent_coordinator.rent_roll import load_rent_roll
from rent_coordinator.store import User

DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic"
OWNER = User("owner", "owner")
REVIEWER = User("rev", "reviewer")
EXPORT = DATA / "company_phone_export_2026-11.csv"


def rows(name):
    with (DATA / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def loaded(store):
    load_rent_roll(store, DATA, REVIEWER, OWNER)
    report = import_messages(store, EXPORT)
    return store, report


def test_fr05_every_thread_message_attaches_to_its_tenant(loaded):
    store, report = loaded
    expected = {}
    for k in rows("answer_key_threads.csv"):
        for mid in k["message_ids"].split():
            expected[mid] = k["lease_id"]
    # every message the answer key cites is attached to the lease the key names
    for mid, lease_id in expected.items():
        m = store.get("message", mid)
        assert m.status == "Attached" and m.body["lease_id"] == lease_id, mid
        assert m.body["case_id"] == f"C-{lease_id}-2026-11"
    assert report.attached == len(rows("company_phone_export_2026-11.csv")) - 2


def test_fr05_unknown_numbers_are_held_not_guessed(loaded):
    store, report = loaded
    held = store.all("message", status="Unmatched")
    assert report.unmatched == 2 and len(held) == 2
    assert all(m.body["lease_id"] is None for m in held)
    assert len([q for q in store.all("queue_item") if q.body["kind"] == "unknown_number"]) == 2


def test_fr05_language_comes_from_the_lease(loaded):
    store, _ = loaded
    for k in rows("answer_key_threads.csv"):
        mid = k["message_ids"].split()[0]
        assert store.get("message", mid).body["language"] == k["language"]


def test_fr17_repeat_export_adds_nothing(loaded):
    store, _ = loaded
    before = {(m.rid, m.version) for m in store.all("message")}
    again = import_messages(store, DATA / "company_phone_export_2026-11_repeat.csv")
    assert again.skipped_repeats == 5 and again.attached == 0
    assert {(m.rid, m.version) for m in store.all("message")} == before
    assert len([e for e in store.audit("message") if e["control"] == "R10"]) == 5


def test_c11_refuses_exports_not_from_the_company_phone(store, tmp_path):
    load_rent_roll(store, DATA, REVIEWER, OWNER)
    personal = tmp_path / "personal_phone_backup.csv"
    shutil.copy(EXPORT, personal)
    with pytest.raises(NotCompanyPhoneExport):
        import_messages(store, personal)
    assert store.all("message") == []
    assert store.audit()[-1]["control"] == "C11"


def test_call_notes_attach_on_call_channel(loaded):
    store, _ = loaded
    report = add_call_notes(store, OWNER, DATA / "call_notes_2026-11.csv")
    assert report.attached == 2
    notes = [m for m in store.all("message") if m.body["channel"] == "call"]
    assert len(notes) == 2 and all(m.body["case_id"] for m in notes)


def test_hand_attach_moves_message_to_a_tenant(loaded):
    store, _ = loaded
    m = store.all("message", status="Unmatched")[0]
    attach_by_hand(store, REVIEWER, m.rid, "L001")
    m2 = store.get("message", m.rid)
    assert m2.status == "Attached" and m2.body["lease_id"] == "L001" and m2.body["attached_by"] == "rev"
    assert store.get("queue_item", f"Q-unknown-number-{m.rid}").status == "Done"


def test_thread_is_in_time_order(loaded):
    store, _ = loaded
    k = next(k for k in rows("answer_key_threads.csv") if k["thread_id"] == "EN07")
    msgs = thread(store, k["lease_id"])
    assert [m.body["time"] for m in msgs] == sorted(m.body["time"] for m in msgs)
    assert "Monday" in msgs[0].body["text"] and "Wednesday" in msgs[-1].body["text"]
