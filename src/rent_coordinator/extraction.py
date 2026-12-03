"""E6 Extraction Service (extraction half): propose candidates from a tenant's text thread.

What E6 does (Assignment 2, Section 7.2; FR-06, FR-08, FR-16):
  - sends one thread at a time to the GenAI service, through the adapter in llm.py;
  - checks the reply's form before writing anything (C7); a reply that fails is refused whole,
    logged in the audit record, and its messages stay waiting for manual review;
  - writes Candidate status only (C2), each linked to the message(s) it came from (C6), with the
    provider, model and prompt version that produced it (C7, NFR-09);
  - runs for a language only if the labeled test set passed for this model and prompt version
    (C8 gate, NFR-08, NFR-10);
  - on an outage writes nothing and stops (NFR-16). Cases, the daily list and manual entry do
    not use E6, so they keep working.

A candidate changes nothing on its own. The Case Engine reads confirmed or corrected candidates
only, so a wrong extraction cannot move a case until a person has accepted it.

The model says what the tenant said ("Friday", "half"); this module turns that into a date and
an amount (resolve_date, resolve_amount). See extraction_prompt.py for why.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from . import llm as llm_adapter
from .extraction_prompt import CANDIDATE_TYPES, PROMPT_VERSION, SCHEMA, SYSTEM, WEEKDAYS, render_thread
from .store import Actor, Store

E6 = Actor("E6")
GATE_FILE = Path(__file__).resolve().parents[2] / "eval" / "gate.json"

# NFR-08: firm-promise extraction, per language, on amount and date.
PRECISION_MIN = 0.95
RECALL_MIN = 0.85


class FormatError(ValueError):
    """The model's reply is not in the agreed form (C7)."""


# --------------------------------------------------------------------------- gate (C8, NFR-10)

class Gate:
    """Which languages extraction may run for, per model and prompt version.

    The evaluation script writes eval/gate.json after a full run over the labeled threads.
    A language is on only if that run met both NFR-08 thresholds for exactly this model and
    prompt version. A new model or a new prompt has no entry, so it is off until evaluated.
    """

    def __init__(self, entries: Optional[dict] = None):
        self.entries = entries or {}

    @staticmethod
    def key(model: str, prompt_version: str) -> str:
        return f"{model}|{prompt_version}"

    @classmethod
    def load(cls, path: Path = GATE_FILE) -> "Gate":
        if not Path(path).exists():
            return cls()
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def allows(self, language: str, model: str, prompt_version: str = PROMPT_VERSION) -> bool:
        entry = self.entries.get(self.key(model, prompt_version), {}).get(language, {})
        return bool(entry.get("enabled"))

    def set(self, model: str, prompt_version: str, language: str, result: dict) -> None:
        self.entries.setdefault(self.key(model, prompt_version), {})[language] = result

    def save(self, path: Path = GATE_FILE) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(self.entries, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- resolving what was said

def resolve_date(spec: Optional[dict], said_on: date) -> Optional[date]:
    """Turn the tenant's words for a date into a calendar date, counted from the day the message
    was sent. Same rules as the labeled set (scripts/generate_data.py, resolve_date)."""
    if spec is None:
        return None
    kind, value = spec.get("kind"), spec.get("value")
    if kind == "weekday":
        wd = str(value).strip().lower()[:3]
        if wd not in WEEKDAYS:
            raise FormatError(f"unknown weekday {value!r}")
        ahead = (WEEKDAYS.index(wd) - said_on.weekday()) % 7 or 7    # "Friday" said on a Friday = next week
        return said_on + timedelta(days=ahead)
    if kind == "day_of_month":
        n = int(value)
        if not 1 <= n <= 31:
            raise FormatError(f"day of month {value!r} out of range")
        year, month = said_on.year, said_on.month
        if n < said_on.day:                                           # "the 5th" said on the 20th = next month
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        try:
            return date(year, month, n)
        except ValueError:
            return None                                                # "the 31st" in a 30-day month: no date
    if kind == "days_after":
        n = int(value)
        if not 0 <= n <= 60:
            raise FormatError(f"days_after {value!r} out of range")
        return said_on + timedelta(days=n)
    raise FormatError(f"unknown date kind {kind!r}")


def resolve_amount(spec: Optional[dict], rent: float) -> Optional[float]:
    if spec is None:
        return None
    kind = spec.get("kind")
    if kind == "full_rent":
        return float(rent)
    if kind == "half_rent":
        return round(rent / 2, 2)
    if kind == "number":
        try:
            value = float(spec.get("value"))
        except (TypeError, ValueError):
            raise FormatError(f"amount {spec.get('value')!r} is not a number") from None
        if value <= 0:
            raise FormatError(f"amount {value} is not positive")
        return value
    raise FormatError(f"unknown amount kind {kind!r}")


# --------------------------------------------------------------------------- the format check (C7)

def check_reply(data: object, thread_ids: set[str], new_ids: set[str], rent: float,
                days: dict[str, date]) -> list[dict]:
    """Check the model's reply and resolve it into candidate bodies. Raises FormatError if any
    item is out of form; the whole reply is then refused (nothing is written for the thread).

    thread_ids: tenant message IDs sent in the thread. new_ids: those not extracted before.
    A candidate that cites only earlier messages was already proposed and is skipped.
    """
    if not isinstance(data, dict) or not isinstance(data.get("candidates"), list):
        raise FormatError("reply has no candidate list")
    out = []
    for i, item in enumerate(data["candidates"]):
        if not isinstance(item, dict):
            raise FormatError(f"item {i} is not an object")
        ctype = item.get("type")
        if ctype not in CANDIDATE_TYPES:
            raise FormatError(f"item {i}: unknown type {ctype!r}")
        mids = item.get("message_ids")
        if not isinstance(mids, list) or not mids:
            raise FormatError(f"item {i}: no supporting message IDs")             # C6
        unknown = [m for m in mids if m not in thread_ids]
        if unknown:
            raise FormatError(f"item {i}: cites messages not in the thread: {unknown}")
        if not set(mids) & new_ids:
            continue
        said_on = min(days[m] for m in mids)
        amount = resolve_amount(item.get("amount"), rent)
        when = resolve_date(item.get("date"), said_on)
        body = {"type": ctype, "amount": amount, "date": when.isoformat() if when else None,
                "message_ids": sorted(mids), "made_on": said_on.isoformat(),
                "note": (item.get("note") or "").strip(), "evidence": item.get("evidence", ""),
                "amount_said": item.get("amount"), "date_said": item.get("date")}
        if ctype == "firm promise" and (amount is None or when is None):
            # Labeling rule: a firm promise has both an amount and a date. Kept, but as unclear.
            body["type"] = "unclear promise"
            body["format_note"] = "proposed as a firm promise without both amount and date; recorded as unclear"
        out.append(body)
    return out


# --------------------------------------------------------------------------- running extraction

@dataclass
class ExtractionReport:
    provider: str = ""
    model: str = ""
    prompt_version: str = PROMPT_VERSION
    cases_sent: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    refused: list[tuple[str, str]] = field(default_factory=list)        # (case, reason)
    gated_off: list[tuple[str, str]] = field(default_factory=list)      # (case, language)
    outage: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0


def _day(ts: str) -> date:
    return datetime.fromisoformat(ts).date()


def pending_cases(store: Store) -> dict[str, list]:
    """Cases with tenant texts not yet extracted. Call notes are typed by the owner, who enters
    any promise from a call by hand, so they are not sent."""
    out: dict[str, list] = {}
    for m in store.all("message", status="Attached"):
        b = m.body
        if b.get("case_id") and b.get("sender") == "tenant" and b.get("channel") == "text":
            out.setdefault(b["case_id"], []).append(m)
    return out


def _thread_for(store: Store, case_id: str) -> list:
    msgs = [m for m in store.all("message") if m.body.get("case_id") == case_id and m.body.get("channel") == "text"
            and m.status in ("Attached", "Extracted")]
    return sorted(msgs, key=lambda m: (m.body["time"], m.rid))


def extract_case(store: Store, client, case_id: str, report: ExtractionReport) -> list[str]:
    """Send one case's thread, check the reply, write candidates. Raises LLMUnavailable on outage."""
    case = store.get("case", case_id)
    if case is None:
        raise ValueError(f"no case {case_id}")
    rent = float(case.body["amount_due"])
    msgs = _thread_for(store, case_id)
    tenant_ids = {m.rid for m in msgs if m.body["sender"] == "tenant"}
    new_ids = {m.rid for m in msgs if m.body["sender"] == "tenant" and m.status == "Attached"}
    days = {m.rid: _day(m.body["time"]) for m in msgs}
    user = render_thread(rent, [{"id": m.rid, "day": days[m.rid].isoformat(), "weekday": days[m.rid].strftime("%a"),
                                 "sender": m.body["sender"], "text": m.body["text"]} for m in msgs])

    result = client.complete_json(SYSTEM, user, SCHEMA)       # LLMUnavailable propagates
    report.cases_sent.append(case_id)
    report.input_tokens += result.input_tokens
    report.output_tokens += result.output_tokens
    report.seconds += result.seconds

    try:
        bodies = check_reply(result.data, tenant_ids, new_ids, rent, days)
    except (FormatError, ValueError, TypeError) as e:
        store.log_refusal(E6, "extract", "candidate", case_id, "C7", f"reply refused, nothing written: {e}")
        report.refused.append((case_id, str(e)))
        return []

    at = store.clock().isoformat(timespec="seconds")
    n = len([c for c in store.all("candidate") if c.rid.startswith(f"K-{case_id}-G")])
    written = []
    for body in bodies:
        n += 1
        cid = f"K-{case_id}-G{n}"
        store.write(E6, "candidate", cid, "Candidate", {
            "case_id": case_id, **body, "source": "genai", "provider": result.provider,
            "model": result.model, "prompt_version": PROMPT_VERSION, "extracted_at": at})
        written.append(cid)
    for m in msgs:
        if m.rid in new_ids:
            store.write(E6, "message", m.rid, "Extracted",
                        dict(m.body, extracted_at=at, prompt_version=PROMPT_VERSION, model=result.model))
    report.candidates += written
    return written


def extract_pending(store: Store, client=None, gate: Optional[Gate] = None, enforce_gate: bool = True,
                    case_ids: Optional[list[str]] = None) -> ExtractionReport:
    """Extract every case with new tenant texts (or just case_ids). Safe to run at any time:
    with the service down it writes nothing and reports the outage."""
    report = ExtractionReport()
    if client is None:
        try:
            client = llm_adapter.from_env()
        except llm_adapter.LLMUnavailable as e:
            report.outage = str(e)
            return report
    report.provider, report.model = client.provider, client.model
    gate = gate if gate is not None else Gate.load()

    pending = pending_cases(store)
    for case_id in sorted(case_ids if case_ids is not None else pending):
        if case_id not in pending:
            continue
        lease = store.get("lease", store.get("case", case_id).body["lease_id"])
        language = lease.body.get("language", "en")
        if enforce_gate and not gate.allows(language, client.model):
            report.gated_off.append((case_id, language))               # C8: stays for manual review
            continue
        try:
            extract_case(store, client, case_id, report)
        except llm_adapter.LLMUnavailable as e:
            report.outage = str(e)                                      # NFR-16: stop; the rest waits
            break
    return report
