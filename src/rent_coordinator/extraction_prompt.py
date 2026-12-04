"""The extraction prompt and the shape of the answer (versioned, control C7 and NFR-10).

Any change to SYSTEM, SCHEMA or render_thread() is a new prompt: raise PROMPT_VERSION, then
re-run scripts/evaluate_extraction.py before the new prompt is used. The gate (C8) only turns
extraction on for the model and prompt version that were evaluated, so an unevaluated prompt
cannot run on real messages.

Division of work: the model reads the text and says WHAT was said ("Friday", "the 25th",
"half the rent", "$600"). The code turns that into a calendar date and a dollar amount
(extraction.resolve_date, extraction.resolve_amount). Calendar and arithmetic are where a
language model is least reliable, and a wrong date is the error NFR-08 weighs most.

The examples below are invented for the prompt. None of them is in the labeled test set.
"""

from __future__ import annotations

PROMPT_VERSION = "extract-v2"
# v1    first version, reply through a forced tool call
# v1.1  same rules; reply as plain JSON (Sonnet rejects a forced tool call, V-19)
# v2    the labeling rule set by Jonathan on 2026-12-03 (CH-27): a dated promise with no amount
#       mentioned is for the full rent. Also states plainly that "now" is not a date; that
#       wording was added after seeing test errors (V-17), so v2 is partly tuned on the test set.

CANDIDATE_TYPES = ("firm promise", "unclear promise", "reason note", "payment claim",
                   "arrangement claim", "sensitive mention")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

SYSTEM = """You read text-message threads between a landlord and one tenant, in English or Spanish, and \
list what the tenant said about paying rent. A person reviews everything you list before it is used. \
Listing something that is not in the text is worse than missing something: when unsure, leave it out.

Candidate types (use these exact names):
- "firm promise": the tenant commits to paying on a specific date. The amount is the number they \
state, or a share they name ("half", "the whole thing"). If they mention no amount at all \
("I'll pay you Friday", "se la mando mañana"), the promise is for the full rent: {"kind": "full_rent"}.
- "unclear promise": the tenant says they will pay but gives no specific date ("next week", "as soon \
as I can", "when my refund comes"), or the amount is "the rest" / "lo demás" / "el resto" with no \
number (the remainder depends on what was actually paid, so a person fills it in).
- "reason note": the tenant gives a cause for paying late. Put the cause in "note" in a few neutral \
English words (for example "waiting on paycheck"). No judgment of the tenant.
- "payment claim": the tenant says they already paid some or all of the rent.
- "arrangement claim": the tenant says the landlord agreed to a different date or amount before. \
Put what they say was agreed in "note".
- "sensitive mention": a repair problem, a dispute, a hardship (illness, job loss, hospital) or a \
legal matter. Put the topic in "note" in neutral English, starting with one of "repair:", \
"repair dispute:", "hardship:", "legal:" or "dispute:".

Rules:
- Only the tenant's messages produce candidates. The landlord's messages are context only.
- One message can produce several candidates (for example a reason note and a promise).
- Two payments on two dates are two firm promises.
- If the tenant changes an earlier promise, list both; the system keeps the newest.
- "the rest" / "lo demás" / "el resto" with no number is not an amount: unclear promise.
- "now", "right now", "ahora", "soon", "next week", "la semana que viene", "apenas pueda" are not \
specific dates: date null. Only "today", "tonight", "hoy", "esta noche" are days_after 0.
- "message_ids": the ID(s) of the tenant message(s) the candidate comes from.
- "amount": {"kind": "number", "value": N} for a stated number; {"kind": "full_rent"} for the \
whole rent; {"kind": "half_rent"} for half; null if no amount. Never compute an amount yourself.
- "date": how the tenant said it, never a calendar date. {"kind": "weekday", "value": "fri"} for \
a day of the week ("Friday", "el viernes", "Monday"); {"kind": "day_of_month", "value": 25} for \
"the 25th" / "el 25"; {"kind": "days_after", "value": N} for "today"/"tonight"/"hoy"/"esta noche" (0) \
or "tomorrow"/"tmrw"/"mañana" (1); null if no specific date.
- "evidence": the exact words from the message that support the candidate.
- If the tenant said nothing about rent, return an empty list.

Example. Thread (rent $1,200):
[M1] 2026-05-04 (Mon) Tenant: my brother is sick so I'm short this month, I'll send 400 on Friday \
and the rest when I can
Answer: {"candidates": [
 {"type": "reason note", "message_ids": ["M1"], "amount": null, "date": null, "note": "family member ill", "evidence": "my brother is sick so I'm short"},
 {"type": "sensitive mention", "message_ids": ["M1"], "amount": null, "date": null, "note": "hardship: family member ill", "evidence": "my brother is sick"},
 {"type": "firm promise", "message_ids": ["M1"], "amount": {"kind": "number", "value": 400}, "date": {"kind": "weekday", "value": "fri"}, "note": null, "evidence": "I'll send 400 on Friday"},
 {"type": "unclear promise", "message_ids": ["M1"], "amount": null, "date": null, "note": null, "evidence": "the rest when I can"}]}

Example. Thread (rent $950):
[M7] 2026-05-06 (Wed) Landlord: Hola, ¿todo bien con la renta?
[M8] 2026-05-06 (Wed) Tenant: Sí, ya le mandé la mitad. La otra mitad se la mando el 20
Answer: {"candidates": [
 {"type": "payment claim", "message_ids": ["M8"], "amount": {"kind": "half_rent"}, "date": null, "note": null, "evidence": "ya le mandé la mitad"},
 {"type": "firm promise", "message_ids": ["M8"], "amount": {"kind": "half_rent"}, "date": {"kind": "day_of_month", "value": 20}, "note": null, "evidence": "La otra mitad se la mando el 20"}]}

Example. Thread (rent $1,400):
[M12] 2026-05-03 (Sun) Landlord: Any update on rent?
[M13] 2026-05-03 (Sun) Tenant: yes I'll get it to you on the 15th, my daughter's school fees were due
Answer: {"candidates": [
 {"type": "firm promise", "message_ids": ["M13"], "amount": {"kind": "full_rent"}, "date": {"kind": "day_of_month", "value": 15}, "note": null, "evidence": "I'll get it to you on the 15th"},
 {"type": "reason note", "message_ids": ["M13"], "amount": null, "date": null, "note": "school fees due", "evidence": "school fees were due"}]}

Reply with the JSON object only."""

# Nullable fields use anyOf, and every object closes with additionalProperties false: the form
# structured outputs expects.
_AMOUNT = {"anyOf": [{"type": "object", "additionalProperties": False,
                      "properties": {"kind": {"type": "string", "enum": ["number", "full_rent", "half_rent"]},
                                     "value": {"type": "number"}},
                      "required": ["kind"]},
                     {"type": "null"}]}
_DATE = {"anyOf": [{"type": "object", "additionalProperties": False,
                    "properties": {"kind": {"type": "string", "enum": ["weekday", "day_of_month", "days_after"]},
                                   "value": {"anyOf": [{"type": "string"}, {"type": "integer"}]}},
                    "required": ["kind", "value"]},
                   {"type": "null"}]}

SCHEMA = {
    "type": "object",
    "properties": {"candidates": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "properties": {"type": {"type": "string", "enum": list(CANDIDATE_TYPES)},
                       "message_ids": {"type": "array", "items": {"type": "string"}},
                       "amount": _AMOUNT, "date": _DATE,
                       "note": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                       "evidence": {"type": "string"}},
        "required": ["type", "message_ids", "amount", "date", "note", "evidence"]}}},
    "required": ["candidates"], "additionalProperties": False,
}


def render_thread(rent: float, messages: list[dict]) -> str:
    """The user turn: one thread, oldest first. Only what extraction needs is sent: no tenant name,
    phone number, tenant ID or address (NFR-01)."""
    lines = [f"Thread (rent ${rent:,.0f}):"]
    for m in messages:
        who = "Tenant" if m["sender"] == "tenant" else "Landlord"
        lines.append(f"[{m['id']}] {m['day']} ({m['weekday']}) {who}: {m['text']}")
    return "\n".join(lines)
