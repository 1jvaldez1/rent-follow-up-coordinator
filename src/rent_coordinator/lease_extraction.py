"""E1 Lease Intake with GenAI (build step B6): propose a lease's six rent terms from its text.

FR-01 registers the lease; FR-02 proposes the six terms (rent, due day, grace days, late fee,
start date, end date). Nothing proposed is used until a person confirms it (C2): every term is
written as a Candidate, with the words of the lease it came from (C6), and a reviewer confirms or
corrects it in the workbench (E8, C3). Until all six are confirmed the lease has no case (R1).

Division of work, as in B7 (CH-22): the model reads the lease and says what it states, with the
exact words. Code does the arithmetic and the checks:
  - grace days from the first day rent counts as late ("not received before day 18", due on the
    15th: 3 days), or the number of grace days if the lease states it;
  - the end date from a term stated in months ("twelve months beginning January 1, 2027");
  - a late fee stated as a percentage of rent;
  - every quote must appear in the lease, or that term is not proposed (a person enters it).

The leases are scans of the owner's one lease form, filled in by hand (Assignment 1: "every lease
comes from one template"). The form prints the due day (the 1st), the late day (rent not received by
the 3rd) and the late fee ($45.00); rent, dates and occupants are filled in. Variation comes from the
fill-ins and the scan: handwriting, corrections, an addendum, scan noise, an unreadable field.

Privacy (NFR-01, C11): the scan cover sheet (lease ID, unit, tenant name and ID, language) is read by
code and never sent. Because the form is fixed, code can also blank the tenant's name, the property
address and the occupants' names in the body before it is sent.

Any change to SYSTEM, SCHEMA or body_for_model() is a new prompt: raise PROMPT_VERSION and
re-run scripts/evaluate_leases.py. The gate (C8) only turns lease extraction on for an evaluated
model and prompt version.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from .extraction import FormatError, Gate
from .llm import LLMUnavailable
from .rent_roll import TERMS
from .store import Actor, Store, User

PROMPT_VERSION = "lease-v1"
GATE_SCOPE = "leases"          # the gate entry for lease extraction (one entry, all languages)
E1 = Actor("E1")

SYSTEM = """You read the text of one scanned residential lease (a printed form filled in by hand) and \
report six rent terms exactly as the lease states them. A person checks every value against the lease before it is used. Reporting a value \
the lease does not state is worse than leaving it out: when a term is not stated, give null.

For every term give "quote": the shortest exact words copied from the lease that state it (same spelling, \
same numbers, same language). Do not translate or reword the quote.

Terms:
- rent: the monthly rent in dollars as a number. Not a yearly total, a deposit, a fee or a rent increase. \
If an addendum or a handwritten note replaces the rent, give the rent that applies. The text comes from a \
scan: read obvious scan errors as meant (the letter O for a zero, a space inside a number), but if a value \
is marked [illegible] or cannot be read, give null.
- due_day: the day of the month rent is due, as a number ("the first" = 1, "el día primero" = 1).
- grace: give EITHER "days" when the lease states a number of grace days ("a grace period of five days" = 5), \
OR "late_from_day": the first day of the month on which rent counts as late ("not received before day 18 \
is late" = 18; "late if not paid by the end of the 10th" = 11; "received after the 20th is late" = 21). \
Do not compute anything else. The other one is null.
- late_fee: EITHER "amount" in dollars, OR "percent_of_rent" when the fee is a percentage of the rent. Only \
the first fee for late rent: not a daily amount added after it, not other fees. If the lease states no late \
fee, both are null and quote is null.
- start_date: the first day of the lease as YYYY-MM-DD.
- end: EITHER "date" (the last day, YYYY-MM-DD) OR "months" when the lease gives no end date but states its \
length ("1 yr", "a period of 1 year" = 12). The other one is null.

Example (invented): "This lease runs for six (6) months beginning March 1, 2027. Rent is $900.00, due on \
the 3rd. Rent paid after the 7th is late. Late charge: $25." gives rent 900 (quote "$900.00"), due_day 3 \
(quote "due on the 3rd"), grace late_from_day 8 (quote "Rent paid after the 7th is late"), late_fee amount 25 \
(quote "Late charge: $25"), start_date 2027-03-01 (quote "beginning March 1, 2027"), end months 6 (quote \
"six (6) months")."""

_NUM = {"anyOf": [{"type": "number"}, {"type": "null"}]}
_INT = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}


def _obj(**props) -> dict:
    props["quote"] = _STR
    return {"type": "object", "additionalProperties": False, "properties": props, "required": list(props)}


SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "rent": _obj(amount=_NUM),
        "due_day": _obj(day=_INT),
        "grace": _obj(days=_INT, late_from_day=_INT),
        "late_fee": _obj(amount=_NUM, percent_of_rent=_NUM),
        "start_date": _obj(date=_STR),
        "end": _obj(date=_STR, months=_INT),
    },
    "required": ["rent", "due_day", "grace", "late_fee", "start_date", "end"],
}

COVER = re.compile(r"^(SCAN COVER SHEET\b|(Lease ID|Premises|Tenant|Landlord|Language):)", re.IGNORECASE)


# --------------------------------------------------------------------------- the lease file

def parse_cover(text: str) -> dict:
    """The cover lines the office puts on every lease: read by code, never sent to the model."""
    def find(pattern: str) -> Optional[str]:
        m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        return m.group(1).strip() if m else None
    return {"lease_id": find(r"^Lease ID:\s*(\S+)"), "unit_id": find(r"^Premises:\s*Unit\s+(\S+)"),
            "tenant_id": find(r"Tenant ID\s+(T\d+)"), "language": (find(r"^Language:\s*(\w+)") or "en").lower()}


def body_for_model(text: str) -> str:
    """The lease as sent to the model: no cover sheet, and the tenant's name, the property address and
    the occupants' names blanked (NFR-01, C11). The form's fixed wording anchors each blank."""
    name = re.search(r"^Tenant:\s*(.+?)\s*\(Tenant ID", text, re.MULTILINE)
    body = "\n".join(line for line in text.splitlines() if not COVER.match(line.strip())).strip()
    body = re.sub(r"(referred to as LANDLORD, and ).+?(, referred to as TENANT)", r"\1[TENANT]\2", body)
    body = re.sub(r"(This property located at ).+?(, is to be leased)", r"\1[ADDRESS]\2", body)
    body = re.sub(r"^(\d\. )(?!_)\S.*?(\s{2,}\S+)$", r"\1[OCCUPANT]\2", body, flags=re.MULTILINE)
    if name:
        body = body.replace(name.group(1), "[TENANT]")
    return body


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("’", "'").replace("“", '"').replace("”", '"')).strip().lower()


# --------------------------------------------------------------------------- format check and arithmetic

def _iso(s: Optional[str]) -> Optional[date]:
    if s is None:
        return None
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        raise FormatError(f"not a YYYY-MM-DD date: {s!r}")


def add_months(start: date, months: int) -> date:
    """The last day of a term of `months` months beginning on `start`."""
    y, m = divmod(start.month - 1 + months, 12)
    y, m = start.year + y, m + 1
    day = min(start.day, calendar.monthrange(y, m)[1])
    return date(y, m, day) - timedelta(days=1)


def _whole(x: float):
    return int(x) if float(x).is_integer() else round(float(x), 2)


def check_reply(data: object, lease_text: str) -> tuple[dict, dict]:
    """Return (terms, problems). terms: term -> (value, quote) for every term that passed.
    problems: term -> why it is not proposed (a person enters it).
    A reply that does not have the schema's shape is refused whole (FormatError, C7)."""
    if not isinstance(data, dict) or "_unparsed" in data:
        raise FormatError("reply is not a JSON object")
    for key in SCHEMA["required"]:
        if not isinstance(data.get(key), dict):
            raise FormatError(f"reply has no {key!r} object")
    text = _norm(lease_text)
    terms: dict = {}
    problems: dict = {}

    def quoted(name: str, part: dict) -> Optional[str]:
        q = part.get("quote")
        if not q:
            problems[name] = "the model gave no quote"
            return None
        if _norm(q) not in text:
            problems[name] = f"quote not found in the lease: {q!r}"
            return None
        return q

    r = data["rent"]
    if r.get("amount") is None:
        problems["rent"] = "not stated"
    elif not isinstance(r["amount"], (int, float)) or r["amount"] <= 0:
        raise FormatError(f"rent is not a positive number: {r['amount']!r}")
    elif (q := quoted("rent", r)):
        terms["rent"] = (_whole(r["amount"]), q)

    d = data["due_day"]
    if d.get("day") is None:
        problems["due_day"] = "not stated"
    elif not isinstance(d["day"], int) or not 1 <= d["day"] <= 31:
        raise FormatError(f"due day is not 1 to 31: {d['day']!r}")
    elif (q := quoted("due_day", d)):
        terms["due_day"] = (d["day"], q)

    g = data["grace"]
    due = terms.get("due_day", (None,))[0]
    if g.get("days") is not None and g.get("late_from_day") is not None:
        problems["grace_days"] = "both a number of days and a late day were given"
    elif g.get("days") is not None:
        if (q := quoted("grace_days", g)):
            terms["grace_days"] = (int(g["days"]), q)
    elif g.get("late_from_day") is not None:
        if due is None:
            problems["grace_days"] = "late day given, but no due day to count from"
        elif (q := quoted("grace_days", g)):
            days = int(g["late_from_day"]) - due
            if not 0 <= days <= 20:
                problems["grace_days"] = f"late from day {g['late_from_day']} with rent due on day {due} is not a grace period"
            else:
                terms["grace_days"] = (days, q)
    else:
        problems["grace_days"] = "not stated"

    f = data["late_fee"]
    rent = terms.get("rent", (None,))[0]
    if f.get("amount") is not None:
        if (q := quoted("late_fee", f)):
            terms["late_fee"] = (_whole(f["amount"]), q)
    elif f.get("percent_of_rent") is not None:
        if rent is None:
            problems["late_fee"] = "a percentage of rent, but no rent to apply it to"
        elif (q := quoted("late_fee", f)):
            terms["late_fee"] = (_whole(round(rent * float(f["percent_of_rent"]) / 100, 2)), q)
    else:
        problems["late_fee"] = "not stated"

    s = data["start_date"]
    start = _iso(s.get("date"))
    if start is None:
        problems["start_date"] = "not stated"
    elif (q := quoted("start_date", s)):
        terms["start_date"] = (start.isoformat(), q)

    e = data["end"]
    end = _iso(e.get("date"))
    if end is None and e.get("months") is not None and start is not None:
        end = add_months(start, int(e["months"]))
    if end is None:
        problems["end_date"] = "not stated"
    elif start is not None and end <= start:
        problems["end_date"] = f"ends {end} on or before it starts {start}"
    elif (q := quoted("end_date", e)):
        terms["end_date"] = (end.isoformat(), q)
    return terms, problems


# --------------------------------------------------------------------------- extraction into the store

@dataclass
class LeaseReport:
    lease_id: Optional[str]
    source_file: str
    proposed: dict = field(default_factory=dict)      # term -> (value, quote)
    problems: dict = field(default_factory=dict)      # term -> reason, for a person to enter
    model: str = ""
    prompt_version: str = PROMPT_VERSION
    outage: Optional[str] = None
    refused: Optional[str] = None
    gated_off: bool = False
    input_tokens: int = 0
    output_tokens: int = 0


def registered(store: Store, lease_id: str) -> bool:
    return store.get("lease", lease_id) is not None


def extract_lease(store: Store, client, path: Path, source_file: str, gate: Optional[Gate] = None,
                  enforce_gate: bool = True, write: bool = True) -> LeaseReport:
    """Register a lease (FR-01) and propose its six terms (FR-02) as Candidates, each with its quote.
    Refuses a lease that is already registered: confirmed terms are never overwritten by a model (C3).
    With write=False (the evaluation) nothing is written."""
    text = path.read_text(encoding="utf-8")
    cover = parse_cover(text)
    rep = LeaseReport(lease_id=cover["lease_id"], source_file=source_file)
    if not cover["lease_id"]:
        rep.refused = "the lease has no 'Lease ID:' cover line"
        return rep
    if write and registered(store, cover["lease_id"]):
        rep.refused = f"{cover['lease_id']} is already registered"
        return rep
    if client is None:
        try:
            from .llm import from_env
            client = from_env(recording_env="LLM_LEASE_RECORDING")
        except LLMUnavailable as e:
            rep.outage = str(e)
            return rep
    rep.model = client.model
    if enforce_gate and not (gate or Gate.load()).allows(GATE_SCOPE, client.model, PROMPT_VERSION):
        rep.gated_off = True
        return rep
    try:
        result = client.complete_json(SYSTEM, "Lease:\n\n" + body_for_model(text), SCHEMA)
    except LLMUnavailable as e:
        rep.outage = str(e)
        return rep
    rep.input_tokens, rep.output_tokens = result.input_tokens, result.output_tokens
    try:
        rep.proposed, rep.problems = check_reply(result.data, body_for_model(text))
    except FormatError as e:
        rep.refused = f"format check: {e}"
        if write:
            store.log_refusal(E1, "propose", "rent_term", cover["lease_id"], "C7", rep.refused)
        return rep
    if write:
        store.write(E1, "lease", cover["lease_id"], "Current", {
            "unit_id": cover["unit_id"], "tenant_id": cover["tenant_id"], "language": cover["language"],
            "source_file": source_file, "payers": [], "phone": None})
        for term, (value, quote) in rep.proposed.items():
            store.write(E1, "rent_term", f"{cover['lease_id']}:{term}", "Candidate", {
                "lease_id": cover["lease_id"], "term": term, "value": value,
                "source": {"file": source_file, "field": "quote", "quote": quote},
                "model": client.model, "prompt_version": PROMPT_VERSION})
    return rep


# --------------------------------------------------------------------------- review (E8)

def review_term(store: Store, user: User, lease_id: str, term: str, action: str, value=None) -> None:
    """Confirm or correct a proposed term, or enter one the model did not propose (FR-02, C3).
    A correction keeps the proposed value in the record's history."""
    if term not in TERMS:
        raise ValueError(f"unknown term {term!r}")
    rid = f"{lease_id}:{term}"
    rec = store.get("rent_term", rid)
    e8 = Actor("E8", user)
    if action == "confirm":
        if rec is None or rec.status != "Candidate":
            raise ValueError(f"{rid} is not waiting for review")
        store.write(e8, "rent_term", rid, "Confirmed", {**rec.body, "reviewed_by": user.name})
    elif action in ("correct", "enter"):
        if value is None or value == "":
            raise ValueError("a value is needed")
        value = _whole(float(value)) if term in ("rent", "due_day", "grace_days", "late_fee") else \
            date.fromisoformat(str(value)).isoformat()
        if action == "correct":
            if rec is None:
                raise ValueError(f"{rid} has nothing to correct; enter it instead")
            store.write(e8, "rent_term", rid, "Corrected",
                        {**rec.body, "value": value, "prior_value": rec.body.get("value"), "reviewed_by": user.name})
        else:
            if rec is not None:
                raise ValueError(f"{rid} already has a value; correct it instead")
            lease = store.get("lease", lease_id)
            store.write(e8, "rent_term", rid, "Confirmed", {
                "lease_id": lease_id, "term": term, "value": value, "reviewed_by": user.name,
                "source": {"file": lease.body.get("source_file") if lease else "", "field": "entered by hand"}})
    else:
        raise ValueError(f"unknown action {action!r}")


def lease_files(data_dir: Path) -> list[tuple[str, Path]]:
    """Lease files that can be brought in through lease intake: (source_file, path)."""
    folder = data_dir / "lease_scans"
    return [(f"lease_scans/{p.name}", p) for p in sorted(folder.glob("L*.txt"))] if folder.exists() else []


# --------------------------------------------------------------------------- evaluation (NFR-14)

def _expected(row: dict, term: str):
    raw = (row.get(term) or "").strip()
    if raw == "":
        return None                                  # the lease does not state it: the right answer is blank
    return float(raw) if term in ("rent", "due_day", "grace_days", "late_fee") else raw


def score(predictions: dict, key: dict) -> dict:
    """Per-field accuracy. predictions: lease_id -> {term: value} (a term left out = blank);
    key: lease_id -> answer-key row. A blank is correct only where the key is blank."""
    out = {}
    for t in TERMS:
        correct = 0
        for lid, row in key.items():
            got = predictions.get(lid, {}).get(t)
            want = _expected(row, t)
            if want is None:
                correct += got is None
            elif got is not None:
                correct += (float(got) == want) if isinstance(want, float) else (str(got) == want)
        total = len(key)
        out[t] = {"correct": correct, "total": total, "accuracy": correct / total if total else 0.0}
    return out
