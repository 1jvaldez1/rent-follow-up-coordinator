"""Load the synthetic November data into a store, the same way every time.

Used by the workbench screen (Load demo data) and by the end-to-end tests, so the demo and
the evidence run the same steps: rent roll -> payments -> cash -> messages -> call notes -> Case Engine.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from .case_engine import CaseEngine
from .message_intake import add_call_notes, import_messages
from .payment_intake import enter_cash, import_zelle
from .rent_roll import load_rent_roll
from .store import Store, User

DATA = Path(__file__).resolve().parents[2] / "data" / "synthetic"
OWNER = User("owner", "owner")
REVIEWER = User("reviewer", "reviewer")


def load_november(store: Store, data_dir: Path = DATA, as_of: date = date(2026, 11, 30)) -> dict:
    return {
        "leases": load_rent_roll(store, data_dir, REVIEWER, OWNER),
        "zelle": import_zelle(store, data_dir / "payments_zelle_2026-11.csv"),
        "cash": enter_cash(store, OWNER, data_dir / "cash_entries_2026-11.csv"),
        "messages": import_messages(store, data_dir / "company_phone_export_2026-11.csv"),
        "notes": add_call_notes(store, OWNER, data_dir / "call_notes_2026-11.csv"),
        "engine": CaseEngine(store).run(as_of),
    }
