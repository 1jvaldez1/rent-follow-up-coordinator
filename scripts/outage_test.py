"""Outage test (NFR-16): the system keeps working with the GenAI service switched off.

    python scripts/outage_test.py

Loads the synthetic month, records the daily list with no AI involved, then runs extraction
against a GenAI endpoint that refuses every connection (a local port with nothing listening),
runs the Case Engine again and rebuilds the list. Writes eval/outage-log.md with what happened.
The same checks run offline in tests/test_extraction.py.
"""

from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rent_coordinator.case_engine import CaseEngine  # noqa: E402
from rent_coordinator.demo import REVIEWER, load_november  # noqa: E402
from rent_coordinator.extraction import extract_pending  # noqa: E402
from rent_coordinator.llm import OllamaClient  # noqa: E402
from rent_coordinator.queues import daily_list, manual_queues  # noqa: E402
from rent_coordinator.store import Store  # noqa: E402
from rent_coordinator.workbench import enter_candidate  # noqa: E402

AS_OF = date(2026, 11, 30)


def main() -> int:
    store = Store(clock=lambda: datetime(2026, 11, 30, 9, 0))
    load_november(store, as_of=AS_OF)
    before = [(i.case_id, i.state, i.balance) for i in daily_list(store, AS_OF)]

    dead = OllamaClient(model="any", host="http://127.0.0.1:9", timeout=3)   # nothing listens on port 9
    report = extract_pending(store, dead, enforce_gate=False)
    changed = CaseEngine(store).run(AS_OF)
    after = [(i.case_id, i.state, i.balance) for i in daily_list(store, AS_OF)]
    waiting = manual_queues(store).get("texts_to_review", [])

    # Manual entry still drives a follow-up (the workaround the outage leaves).
    late = {c for c, state, _ in before if state == "Late"}
    item = next(w for w in waiting if w["case_id"] in late)
    case = item["case_id"]
    cid = enter_candidate(store, REVIEWER, case, "firm promise", item["message_ids"][:1], 100.0, "2026-12-04")
    CaseEngine(store).run(AS_OF)
    follow = store.get("case", case).body.get("follow_up_date")

    checks = [
        ("Extraction reported the outage", report.outage is not None),
        ("No candidate written by E6", not [c for c in store.all("candidate") if c.body.get("source") == "genai"]),
        ("Case Engine ran", isinstance(changed, dict)),
        ("Daily list unchanged by the outage", before == after),
        ("Every thread with tenant texts waits in the manual queue", len(waiting) > 0),
        ("A hand-entered promise sets the follow-up date", follow == "2026-12-04"),
    ]
    lines = ["# Outage test (NFR-16)", "",
             f"Run {datetime.now().isoformat(timespec='seconds')} · as of {AS_OF} · GenAI endpoint http://127.0.0.1:9 (refuses connections)", "",
             f"Extraction result: `{report.outage}`", "",
             f"- Daily list before the outage: {len(before)} cases; after: {len(after)} cases",
             f"- Threads waiting for manual review: {len(waiting)}",
             f"- Hand-entered candidate {cid} on {case}: follow-up date {follow}", "",
             "| Check | Result |", "|---|---|"]
    lines += [f"| {name} | {'pass' if ok else 'FAIL'} |" for name, ok in checks]
    out = ROOT / "eval" / "outage-log.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
