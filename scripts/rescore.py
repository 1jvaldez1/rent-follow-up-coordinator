"""Re-score saved runs against the current answer key, with no API call.

    python scripts/rescore.py eval/recordings/claude-haiku-5-5_extract-v1.1.json [more files...]

Used after a label in the key changes (CH-27): each saved response goes through the same format
check and the same date and amount resolution as a live run, and is scored against the key as it
is now. Works for any prompt version, because responses are matched to their thread by the
message IDs they cite, not by the request. A response that cites no message (an empty list)
has nothing to score. Writes eval/results/<recording>_rescored.md; the gate is not changed.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rent_coordinator.demo import DATA, load_november  # noqa: E402
from rent_coordinator.evaluation import cost_usd, load_answer_key, score, summary_markdown  # noqa: E402
from rent_coordinator.extraction import FormatError, check_reply  # noqa: E402
from rent_coordinator.store import Store  # noqa: E402


def rescore(path: Path, store: Store, key: list[dict]) -> dict:
    rec = json.loads(path.read_text(encoding="utf-8"))
    thread_of = {r["case_id"]: (r["thread_id"], r["language"]) for r in key}
    predicted, refused, tokens_in, tokens_out = [], [], 0, 0
    for r in rec["responses"].values():
        tokens_in += r.get("input_tokens", 0)
        tokens_out += r.get("output_tokens", 0)
        data = r["data"]
        cited = [m for c in data.get("candidates", []) if isinstance(c, dict) for m in c.get("message_ids") or []]
        msg = next((store.get("message", m) for m in cited if store.get("message", m)), None)
        if msg is None:
            continue
        case_id = msg.body["case_id"]
        if case_id not in thread_of:
            continue
        msgs = [m for m in store.all("message") if m.body.get("case_id") == case_id and m.body.get("channel") == "text"]
        tenant = {m.rid for m in msgs if m.body["sender"] == "tenant"}
        days = {m.rid: datetime.fromisoformat(m.body["time"]).date() for m in msgs}
        rent = float(store.get("case", case_id).body["amount_due"])
        try:
            bodies = check_reply(data, tenant, tenant, rent, days)
        except (FormatError, ValueError, TypeError) as e:
            refused.append((case_id, str(e)))
            continue
        tid, lang = thread_of[case_id]
        predicted += [{"thread_id": tid, "language": lang, "case_id": case_id, **b} for b in bodies]
    return {"run_at": f"{rec.get('recorded_at', '?')} (re-scored {datetime.now().isoformat(timespec='seconds')})",
            "provider": "re-scored recording", "model": rec["model"], "prompt_version": rec["prompt_version"],
            "calls": len(rec["responses"]), "input_tokens": tokens_in, "output_tokens": tokens_out,
            "cost_usd": cost_usd(rec["model"], tokens_in, tokens_out), "seconds": 0.0,
            "refused": refused, "scores": score(predicted, key)}


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    key = load_answer_key(DATA / "answer_key_threads.csv")
    store = Store()
    load_november(store)
    for arg in sys.argv[1:]:
        path = Path(arg)
        run = rescore(path, store, key)
        md = summary_markdown(run)
        out = ROOT / "eval" / "results" / f"{path.stem}_rescored.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
