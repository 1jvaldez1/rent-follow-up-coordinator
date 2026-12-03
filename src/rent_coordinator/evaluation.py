"""Scoring extraction against the hand-labeled threads (NFR-08, gate C8).

The NFR-08 measure: firm promises, per language. A proposed firm promise is correct when it is
on the right thread with the same amount and the same date as an expected one (each expected
promise can be matched once). Precision = correct / proposed; recall = correct / expected.
Both thresholds must be met for that language's extraction to be switched on.

The other candidate types are scored on type alone (right type on the right thread), as
information for tuning; their notes are free text that a reviewer reads.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

from .extraction import PRECISION_MIN, RECALL_MIN
from .extraction_prompt import CANDIDATE_TYPES
from .store import Store

# Dollars per million tokens (input, output), as seen on the Claude pricing page on 2026-12-03.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00), "claude-opus-5-5": (4.00, 20.00)}


def load_answer_key(path: Path) -> list[dict]:
    rows = []
    with Path(path).open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append({"thread_id": r["thread_id"], "language": r["language"], "case_id": r["case_id"],
                         "type": r["type"], "amount": float(r["amount"]) if r["amount"] else None,
                         "date": r["date"] or None, "message_ids": r["message_ids"].split()})
    return rows


def genai_predictions(store: Store, key: list[dict]) -> list[dict]:
    """Every candidate E6 proposed for a labeled thread, in the same shape as the answer key.
    Status is ignored: what is scored is what the model proposed, before any review."""
    thread_of = {r["case_id"]: (r["thread_id"], r["language"]) for r in key}
    out = []
    for c in store.all("candidate"):
        b = c.body
        if b.get("source") != "genai" or b.get("case_id") not in thread_of:
            continue
        tid, lang = thread_of[b["case_id"]]
        out.append({"thread_id": tid, "language": lang, "case_id": b["case_id"], "type": b["type"],
                    "amount": b.get("amount"), "date": b.get("date"), "message_ids": b["message_ids"],
                    "candidate_id": c.rid, "evidence": b.get("evidence", "")})
    return out


def _ratio(num: int, den: int) -> Optional[float]:
    return None if den == 0 else num / den


def _same(p: dict, e: dict) -> bool:
    return (p["amount"] is not None and e["amount"] is not None and abs(p["amount"] - e["amount"]) < 0.01
            and p["date"] == e["date"])


def score(predicted: list[dict], expected: list[dict]) -> dict:
    expected = [e for e in expected if e["type"] != "NONE"]
    result: dict = {"languages": {}, "misses": [], "wrong": []}
    for lang in sorted({e["language"] for e in expected}):
        exp = [e for e in expected if e["language"] == lang]
        pred = [p for p in predicted if p["language"] == lang]

        # Firm promises: amount and date must both match (NFR-08).
        exp_fp = [e for e in exp if e["type"] == "firm promise"]
        pred_fp = [p for p in pred if p["type"] == "firm promise"]
        unmatched = list(exp_fp)
        correct = 0
        for p in pred_fp:
            hit = next((e for e in unmatched if e["thread_id"] == p["thread_id"] and _same(p, e)), None)
            if hit is None:
                result["wrong"].append(p)
            else:
                unmatched.remove(hit)
                correct += 1
        result["misses"] += unmatched
        precision = _ratio(correct, len(pred_fp))
        recall = _ratio(correct, len(exp_fp))
        passed = (precision if precision is not None else 0.0) >= PRECISION_MIN and \
                 (recall if recall is not None else 0.0) >= RECALL_MIN

        # Every type, on type alone.
        by_type = {}
        for t in CANDIDATE_TYPES:
            e_count = Counter(e["thread_id"] for e in exp if e["type"] == t)
            p_count = Counter(p["thread_id"] for p in pred if p["type"] == t)
            tp = sum(min(e_count[k], p_count[k]) for k in e_count)
            by_type[t] = {"expected": sum(e_count.values()), "proposed": sum(p_count.values()), "correct": tp,
                          "precision": _ratio(tp, sum(p_count.values())), "recall": _ratio(tp, sum(e_count.values()))}

        result["languages"][lang] = {
            "threads": len({e["thread_id"] for e in exp}),
            "firm_promise": {"expected": len(exp_fp), "proposed": len(pred_fp), "correct": correct,
                             "precision": precision, "recall": recall},
            "meets_nfr08": passed,
            "by_type": by_type,
        }
    return result


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> Optional[float]:
    if model not in PRICES:
        return None
    pin, pout = PRICES[model]
    return (input_tokens * pin + output_tokens * pout) / 1_000_000


def pct(x: Optional[float]) -> str:
    return "n/a" if x is None else f"{100 * x:.0f}%"


def summary_markdown(run: dict) -> str:
    """A short report of one evaluation run, for docs and the report."""
    lines = [f"# Extraction evaluation: {run['model']} / {run['prompt_version']}", "",
             f"Run {run['run_at']} · provider {run['provider']} · {run['calls']} threads sent · "
             f"{run['input_tokens']:,} input + {run['output_tokens']:,} output tokens · "
             f"cost {'$%.4f' % run['cost_usd'] if run['cost_usd'] is not None else 'n/a'} · "
             f"{run['seconds']:.0f} s", "",
             "## Firm promises (NFR-08: precision ≥ 95%, recall ≥ 85%, amount and date both correct)", "",
             "| Language | Expected | Proposed | Correct | Precision | Recall | Extraction |",
             "|---|---|---|---|---|---|---|"]
    for lang, s in run["scores"]["languages"].items():
        fp = s["firm_promise"]
        lines.append(f"| {lang} | {fp['expected']} | {fp['proposed']} | {fp['correct']} | {pct(fp['precision'])} | "
                     f"{pct(fp['recall'])} | {'on' if s['meets_nfr08'] else 'off'} |")
    lines += ["", "## All types (type on the right thread; amounts and dates not checked)", "",
              "| Language | Type | Expected | Proposed | Correct | Precision | Recall |", "|---|---|---|---|---|---|---|"]
    for lang, s in run["scores"]["languages"].items():
        for t, v in s["by_type"].items():
            lines.append(f"| {lang} | {t} | {v['expected']} | {v['proposed']} | {v['correct']} | "
                         f"{pct(v['precision'])} | {pct(v['recall'])} |")
    if run["scores"]["wrong"] or run["scores"]["misses"]:
        lines += ["", "## Firm-promise errors", ""]
        for p in run["scores"]["wrong"]:
            lines.append(f"- Wrong: {p['thread_id']} proposed ${p['amount']} on {p['date']} "
                         f"({', '.join(p['message_ids'])}): \"{p.get('evidence', '')}\"")
        for e in run["scores"]["misses"]:
            lines.append(f"- Missed: {e['thread_id']} expected ${e['amount']:,.0f} on {e['date']} ({', '.join(e['message_ids'])})")
    if run.get("refused"):
        lines += ["", "## Replies refused by the format check (C7)", ""]
        lines += [f"- {c}: {why}" for c, why in run["refused"]]
    return "\n".join(lines) + "\n"


def by_thread(predicted: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for p in predicted:
        out[p["thread_id"]].append(p)
    return out
