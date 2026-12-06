"""Evaluate GenAI lease extraction (B6, NFR-14, gate C8).

Runs lease extraction on every lease with an answer key and scores each of the six rent terms:
    template set   data/synthetic/leases/L001-L084.txt   key: rent_roll.csv (84 generated leases, typed)
    scans          data/synthetic/lease_scans/            key: answer_key_leases.csv (12 scans of the owner's
                                                          lease form, filled in by hand)

Usage (needs a GenAI provider; see .env.example):
    python scripts/evaluate_leases.py --record                 # also save responses for replay
    python scripts/evaluate_leases.py --model claude-sonnet-5-5
    python scripts/evaluate_leases.py --set scans              # only the 12 scans

Writes:
    eval/results/<date>_<model>_lease-v1.json and .md    per-field accuracy per set, errors, tokens, cost
    eval/gate.json ("<model>|lease-v1" -> "leases")      on only if every field is at least 95% correct
                                                          over all leases evaluated (NFR-14)
    eval/recordings/<model>_lease-v1.json                 with --record: responses for replay

Nothing is written to a database: the evaluation only proposes and scores.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate_extraction import Recorder  # noqa: E402
from rent_coordinator import llm  # noqa: E402
from rent_coordinator.demo import DATA  # noqa: E402
from rent_coordinator.evaluation import cost_usd  # noqa: E402
from rent_coordinator.extraction import GATE_FILE, Gate  # noqa: E402
from rent_coordinator.lease_extraction import GATE_SCOPE, PROMPT_VERSION, extract_lease, score  # noqa: E402
from rent_coordinator.rent_roll import TERMS  # noqa: E402
from rent_coordinator.store import Store  # noqa: E402

EVAL = ROOT / "eval"
NFR14 = 0.95


def answer_keys() -> dict[str, dict]:
    sets = {}
    with (DATA / "rent_roll.csv").open(encoding="utf-8") as f:
        sets["template"] = {r["lease_id"]: r for r in csv.DictReader(f)}
    with (DATA / "lease_scans" / "answer_key_leases.csv").open(encoding="utf-8") as f:
        sets["scans"] = {r["lease_id"]: r for r in csv.DictReader(f)}
    return sets


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", help="override ANTHROPIC_MODEL (or OLLAMA_MODEL with LLM_PROVIDER=ollama)")
    ap.add_argument("--record", action="store_true", help="save responses to eval/recordings for offline replay")
    ap.add_argument("--no-gate", action="store_true", help="do not update eval/gate.json")
    ap.add_argument("--set", choices=["template", "scans", "both"], default="both")
    args = ap.parse_args()

    llm._load_dotenv()
    if args.model:
        os.environ["OLLAMA_MODEL" if os.environ.get("LLM_PROVIDER") == "ollama" else "ANTHROPIC_MODEL"] = args.model
    try:
        client = llm.from_env(recording_env="LLM_LEASE_RECORDING")
    except llm.LLMUnavailable as e:
        print(f"GenAI service not available: {e}")
        return 2
    if args.record:
        client = Recorder(client)

    keys = answer_keys()
    if args.set != "both":
        keys = {args.set: keys[args.set]}
    store = Store()                                   # never written: write=False
    run_at = datetime.now().isoformat(timespec="seconds")
    run = {"model": client.model, "prompt_version": PROMPT_VERSION, "run_at": run_at, "sets": {}}
    tokens_in = tokens_out = 0
    all_preds, all_key = {}, {}
    for name, key in keys.items():
        print(f"{name}: {len(key)} leases to {client.provider}:{client.model} ({PROMPT_VERSION})")
        preds, errors = {}, []
        for lid, row in key.items():
            path = DATA / row["source_file"]
            rep = extract_lease(store, client, path, row["source_file"], enforce_gate=False, write=False)
            if rep.outage:
                print(f"Stopped: GenAI service unavailable ({rep.outage})")
                return 2
            tokens_in += rep.input_tokens
            tokens_out += rep.output_tokens
            preds[lid] = {t: v for t, (v, _) in rep.proposed.items()}
            if rep.refused:
                errors.append({"lease_id": lid, "refused": rep.refused})
            for t in TERMS:
                want = (row.get(t) or "").strip()
                got = preds[lid].get(t)
                same = (got is None and want == "") or (got is not None and want != "" and (
                    float(got) == float(want) if t in ("rent", "due_day", "grace_days", "late_fee") else str(got) == want))
                if not same:
                    errors.append({"lease_id": lid, "term": t, "expected": want or None, "got": got,
                                   "why": rep.problems.get(t)})
        run["sets"][name] = {"leases": len(key), "fields": score(preds, key), "errors": errors}
        all_preds.update(preds)
        all_key.update(key)
    run["all"] = score(all_preds, all_key)
    run["input_tokens"], run["output_tokens"] = tokens_in, tokens_out
    run["cost_usd"] = cost_usd(client.model, tokens_in, tokens_out)
    meets = all(v["accuracy"] >= NFR14 for v in run["all"].values())
    run["meets_nfr14"] = meets

    stem = f"{run_at[:10]}_{run_at[11:19].replace(':', '')}_{client.model.replace(':', '-')}_{PROMPT_VERSION}"
    (EVAL / "results").mkdir(parents=True, exist_ok=True)
    (EVAL / "results" / f"{stem}.json").write_text(json.dumps(run, indent=2, default=str) + "\n", encoding="utf-8")
    md = [f"# Lease extraction: {client.model}, {PROMPT_VERSION}, {run_at}", "",
          "| Set | Leases | " + " | ".join(TERMS) + " |", "|---|---|" + "---|" * len(TERMS)]
    for name, s in run["sets"].items():
        md.append(f"| {name} | {s['leases']} | " + " | ".join(
            f"{s['fields'][t]['correct']}/{s['fields'][t]['total']}" for t in TERMS) + " |")
    md.append(f"| all | {len(all_key)} | " + " | ".join(f"{run['all'][t]['accuracy']:.0%}" for t in TERMS) + " |")
    md += ["", f"NFR-14 (each field at least 95% correct): {'met' if meets else 'not met'}. "
           f"Tokens {tokens_in} in / {tokens_out} out, cost "
           f"{'$%.4f' % run['cost_usd'] if run['cost_usd'] is not None else 'n/a'}.", "", "## Errors", ""]
    for name, s in run["sets"].items():
        for e in s["errors"]:
            md.append(f"- {name} {e['lease_id']}: " + (e["refused"] if "refused" in e else
                      f"{e['term']} expected {e['expected']}, got {e['got']}" + (f" ({e['why']})" if e.get("why") else "")))
    (EVAL / "results" / f"{stem}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))

    if not args.no_gate and args.set == "both":
        gate = Gate.load(GATE_FILE)
        gate.set(client.model, PROMPT_VERSION, GATE_SCOPE, {
            "enabled": meets, "evaluated_at": run_at, "leases": len(all_key),
            "accuracy": {t: run["all"][t]["accuracy"] for t in TERMS},
            "result_file": f"eval/results/{stem}.json"})
        gate.save(GATE_FILE)
        print(f"Gate {client.model}|{PROMPT_VERSION}: {'on' if meets else 'off'}")

    if args.record:
        (EVAL / "recordings").mkdir(parents=True, exist_ok=True)
        path = EVAL / "recordings" / f"{client.model.replace(':', '-')}_{PROMPT_VERSION}.json"
        path.write_text(json.dumps({"model": client.model, "prompt_version": PROMPT_VERSION, "recorded_at": run_at,
                                    "responses": client.responses}, indent=2) + "\n", encoding="utf-8")
        print(f"Recorded {len(client.responses)} responses to {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
