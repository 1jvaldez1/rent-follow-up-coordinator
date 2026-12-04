"""Evaluate promise extraction on the 40 labeled threads (B7, NFR-08, gate C8, NFR-10).

This is the only script that calls the GenAI service; the tests never do. Only synthetic data
is sent. Run it after any change to the model or the prompt:

    python scripts/evaluate_extraction.py                       # model from .env
    python scripts/evaluate_extraction.py --model claude-sonnet-5-5
    python scripts/evaluate_extraction.py --record              # also save responses for replay

To re-score a saved run after a label changes, with no API call, use scripts/rescore.py.

It loads the synthetic month into a throwaway in-memory store, sends each labeled thread once,
scores the proposals against data/synthetic/answer_key_threads.csv, and writes:

    eval/results/<date>_<model>_<prompt>.json and .md    the scores, errors, tokens and cost
    eval/gate.json                                        per language: on only if NFR-08 is met
    eval/recordings/<model>_<prompt>.json                 with --record: responses for replay

The answer key counts as evidence only after the labels have been checked by hand
(DATA_INVENTORY.md). The gate is written either way; the report says which.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rent_coordinator import llm  # noqa: E402
from rent_coordinator.demo import DATA, load_november  # noqa: E402
from rent_coordinator.evaluation import (cost_usd, genai_predictions, load_answer_key, score,  # noqa: E402
                                         summary_markdown)
from rent_coordinator.extraction import GATE_FILE, Gate, extract_pending  # noqa: E402
from rent_coordinator.extraction_prompt import PROMPT_VERSION  # noqa: E402
from rent_coordinator.store import Store  # noqa: E402

EVAL = ROOT / "eval"


class Recorder:
    """Wraps a client and keeps each request's response, so a run can be replayed offline."""

    def __init__(self, client):
        self.client, self.provider, self.model = client, client.provider, client.model
        self.responses: dict[str, dict] = {}

    def complete_json(self, system, user, schema):
        r = self.client.complete_json(system, user, schema)
        self.responses[llm.request_key(system, user)] = {"data": r.data, "input_tokens": r.input_tokens,
                                                         "output_tokens": r.output_tokens}
        return r


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", help="override ANTHROPIC_MODEL (or OLLAMA_MODEL with LLM_PROVIDER=ollama)")
    ap.add_argument("--record", action="store_true", help="save responses to eval/recordings for offline replay")
    ap.add_argument("--no-gate", action="store_true", help="do not update eval/gate.json")
    args = ap.parse_args()

    llm._load_dotenv()
    if args.model:
        os.environ["OLLAMA_MODEL" if os.environ.get("LLM_PROVIDER") == "ollama" else "ANTHROPIC_MODEL"] = args.model
    try:
        client = llm.from_env()
    except llm.LLMUnavailable as e:
        print(f"GenAI service not available: {e}")
        return 2
    if args.record:
        client = Recorder(client)

    key = load_answer_key(DATA / "answer_key_threads.csv")
    store = Store()
    load_november(store)
    cases = sorted({r["case_id"] for r in key})
    print(f"{len(cases)} labeled threads; sending those with tenant texts to {client.provider}:{client.model} "
          f"(prompt {PROMPT_VERSION}), one at a time ...")
    report = extract_pending(store, client, enforce_gate=False, case_ids=cases)
    if report.outage:
        print(f"Stopped after {len(report.cases_sent)} threads: {report.outage}")
        print("Nothing was saved.")
        return 2

    scores = score(genai_predictions(store, key), key)
    run_at = datetime.now().isoformat(timespec="seconds")
    run = {"run_at": run_at, "provider": report.provider, "model": report.model, "prompt_version": PROMPT_VERSION,
           "calls": len(report.cases_sent), "input_tokens": report.input_tokens, "output_tokens": report.output_tokens,
           "cost_usd": cost_usd(report.model, report.input_tokens, report.output_tokens), "seconds": report.seconds,
           "refused": report.refused, "scores": scores}

    # Date and time in the name, so a repeat run on the same day keeps the earlier one.
    stem = f"{run_at[:10]}_{run_at[11:13]}{run_at[14:16]}{run_at[17:19]}_{report.model.replace(':', '-')}_{PROMPT_VERSION}"
    (EVAL / "results").mkdir(parents=True, exist_ok=True)
    (EVAL / "results" / f"{stem}.json").write_text(json.dumps(run, indent=2, default=str) + "\n", encoding="utf-8")
    md = summary_markdown(run)
    (EVAL / "results" / f"{stem}.md").write_text(md, encoding="utf-8")
    print(md)

    if not args.no_gate:
        gate = Gate.load(GATE_FILE)
        for lang, s in scores["languages"].items():
            fp = s["firm_promise"]
            gate.set(report.model, PROMPT_VERSION, lang, {
                "enabled": s["meets_nfr08"], "precision": fp["precision"], "recall": fp["recall"],
                "expected": fp["expected"], "evaluated_at": run_at, "result_file": f"eval/results/{stem}.json"})
        gate.save(GATE_FILE)
        print("Gate updated:", {lang: ("on" if s["meets_nfr08"] else "off") for lang, s in scores["languages"].items()})

    if args.record:
        (EVAL / "recordings").mkdir(parents=True, exist_ok=True)
        path = EVAL / "recordings" / f"{report.model.replace(':', '-')}_{PROMPT_VERSION}.json"
        path.write_text(json.dumps({"model": report.model, "prompt_version": PROMPT_VERSION, "recorded_at": run_at,
                                    "responses": client.responses}, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        print(f"Recorded {len(client.responses)} responses to {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
