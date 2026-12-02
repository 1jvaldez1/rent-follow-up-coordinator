"""B1 checks: the synthetic data set is complete, consistent and reproducible.

These do not replace the hand check of the answer keys recorded in DATA_INVENTORY.md.
"""

import csv
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "synthetic"


def rows(name):
    with (DATA / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_every_file_is_in_the_inventory():
    inventory = (DATA / "DATA_INVENTORY.md").read_text()
    for path in DATA.glob("*.csv"):
        assert f"`{path.name}`" in inventory, f"{path.name} has no source listed (NFR-01)"
    assert "`leases/L###.txt`" in inventory


def test_eighty_units_and_every_lease_has_a_file():
    roll = rows("rent_roll.csv")
    assert len({r["unit_id"] for r in roll}) == 80
    assert sum(r["status"] == "Current" for r in roll) == 80
    for r in roll:
        assert (DATA / r["source_file"]).exists()


def test_case_key_covers_every_lease_once():
    roll, key = rows("rent_roll.csv"), rows("answer_key_cases.csv")
    assert sorted(r["lease_id"] for r in roll) == sorted(k["lease_id"] for k in key)
    for k in key:
        if k["expected_state"] == "NO_CASE":
            continue
        assert int(k["amount_due"]) - int(k["expected_paid"]) == int(k["expected_balance"])


def test_every_payment_row_has_an_expected_outcome():
    keyed = {(k["source"], k["txn_id"]) for k in rows("answer_key_payments.csv")}
    for r in rows("payments_zelle_2026-11.csv"):
        assert ("zelle", r["txn_id"]) in keyed
    for r in rows("payments_zelle_2026-11_reexport.csv"):
        assert ("zelle_reexport", r["txn_id"]) in keyed
    for r in rows("cash_entries_2026-11.csv"):
        assert ("cash", r["entry_id"]) in keyed


def test_payments_fall_inside_the_test_month():
    for r in rows("payments_zelle_2026-11.csv"):
        assert r["date"].startswith("2026-11")


def test_generator_is_deterministic(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_data.py"), "--out", str(tmp_path)],
                   check=True, capture_output=True)
    for name in ["rent_roll.csv", "payments_zelle_2026-11.csv", "answer_key_cases.csv"]:
        assert (tmp_path / name).read_text() == (DATA / name).read_text()
