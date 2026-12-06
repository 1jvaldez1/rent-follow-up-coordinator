"""Owner view screen: John's day at a glance (Streamlit). CH-33.

Run:  streamlit run app/owner_app.py --server.port 8502

It opens the same database as the staff workbench (app/workbench_app.py). It is signed in as
the owner only and shows only what the owner does: decide, approve a text, send it from the
company phone and mark it sent. The summary comes from rent_coordinator.owner_view and every
action from rent_coordinator.workbench, so no rule lives in this file.
"""

from __future__ import annotations

import os
from datetime import date, datetime, time
from pathlib import Path

import streamlit as st

from rent_coordinator.demo import outdated_data
from rent_coordinator.owner_view import owner_day
from rent_coordinator.store import Store, User
from rent_coordinator.workbench import DECISION_TYPES, approve_draft, decide_on_flag, mark_sent

DB = Path(os.environ.get("RFC_DB", "rent_coordinator_demo.db"))
OWNER = User("owner", "owner")
KIND = {"late_reminder": "Late reminder", "promise_reminder": "Promise reminder",
        "clarifying_question": "Question back to tenant"}
STAFF = {"texts_to_review": "texts to read", "clarifying_question": "questions to ask",
         "unmatched_payment": "payments with no tenant", "unknown_number": "unknown numbers",
         "excess_payment": "overpayments", "candidates_to_review": "items to check"}

st.set_page_config(page_title="Today - Owner", layout="centered")


def get_store() -> Store:
    if "store" not in st.session_state:
        st.session_state.store = Store(
            str(DB), clock=lambda: datetime.combine(st.session_state.get("as_of", date(2026, 11, 30)), time(9)),
            any_thread=True)
    return st.session_state.store


def money(x) -> str:
    return f"${x:,.0f}" if x is not None else "-"


def esc(text: str) -> str:
    """Streamlit reads text between two $ signs as math; amounts must show as written."""
    return text.replace("$", r"\$")


def act(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
        st.rerun()
    except Exception as e:  # noqa: BLE001 - show any refusal to the owner
        st.error(str(e))


def decision_form(flag_id: str) -> None:
    """The owner's answer to one flag: a decision the Case Engine acts on (grace or a plan moves
    the case to Promised, close closes it), or a note. Recorded as his, with the flag resolved."""
    dtype = st.selectbox("Decision", DECISION_TYPES, key=f"t-{flag_id}", index=None,
                         placeholder="Choose what to do", format_func=lambda t: t[0].upper() + t[1:])
    when = amount = None
    if dtype in ("grace", "payment plan"):
        when = st.date_input("Until" if dtype == "grace" else "Pay by", value=None, key=f"w-{flag_id}")
    if dtype == "payment plan":
        amount = st.number_input("Amount (blank = the whole balance)", min_value=0.0, step=25.0,
                                 value=None, key=f"m-{flag_id}")
    note = st.text_input("Note", key=f"n-{flag_id}")
    ready = dtype is not None and (when is not None or dtype not in ("grace", "payment plan")) \
        and (dtype != "note" or bool(note))
    if st.button("Done", key=f"r-{flag_id}", disabled=not ready):
        act(decide_on_flag, store, OWNER, flag_id, dtype, note, amount or None,
            when.isoformat() if when else None, as_of)


as_of = st.sidebar.date_input("Day", value=date(2026, 11, 30), key="as_of")
st.sidebar.caption("Same data as the staff workbench. Staff runs the Case Engine there.")

if not DB.exists():
    st.info("No data yet. Load the demo data in the staff workbench first.")
    st.stop()
store = get_store()
if not store.all("lease"):
    st.info("No data yet. Load the demo data in the staff workbench first.")
    st.stop()
if (old := outdated_data(store)):
    st.warning(f"{old} Load the demo data again in the staff workbench.")
    st.stop()

day = owner_day(store, as_of)

# ------------------------------------------------------------------ header and the month
st.caption(f"Owner view · {as_of:%A, %B} {as_of.day}")
st.title("Good morning, John")
st.write(f"**{day.needs_owner}** item(s) need you today. Staff has the rest.")
if day.import_stale:
    st.warning(f"Payments last imported {day.latest_import or 'never'}. Numbers may be behind.")

with st.container(border=True):
    st.markdown(f"**{as_of:%B} rent**")
    c1, c2, c3 = st.columns(3)
    c1.metric("Collected", money(day.collected))
    c2.metric("Due", money(day.due))
    c3.metric("Still out", money(day.outstanding), help=f"{day.tenants_owing} tenant(s) still owe")
    st.progress(min(day.collected / day.due, 1.0) if day.due else 0.0)
    s = day.status_counts
    st.caption(f"Paid in full {s.get('Closed', 0)} · Escalated {s.get('Escalated', 0)} · "
               f"Paid part {s.get('Partial', 0)} · Late {s.get('Late', 0)} · Promised {s.get('Promised', 0)}")

# ------------------------------------------------------------------ 1. decide
st.subheader(f"1 · Decide ({len(day.decide)})")
if not day.decide:
    st.caption("Nothing to decide.")
for line in day.decide:
    with st.container(border=True):
        st.markdown(esc(f"**{line.lease_id}** · balance {money(line.balance)}"))
        for item in line.items:
            st.markdown(esc(item["plain"]))
            with st.expander("Details"):
                st.caption(esc(item["message"]))
            decision_form(item["flag_id"])

# ------------------------------------------------------------------ 2. broken promises
st.subheader(f"2 · Broken promises ({len(day.broken_promises)})")
if not day.broken_promises:
    st.caption("No broken promises.")
for line in day.broken_promises:
    with st.container(border=True):
        st.markdown(esc(f"**{line.lease_id}** · balance {money(line.balance)}"))
        for item in line.items:
            st.markdown(esc(item["plain"]))
            with st.expander("Details"):
                st.caption(esc(item["message"]))
            decision_form(item["flag_id"])

if day.promises_today:
    st.subheader(f"Promised for today ({len(day.promises_today)})")
    for p in day.promises_today:
        st.markdown(esc(f"**{p['lease_id']}** · {money(p['balance'])}"))

# ------------------------------------------------------------------ 3. texts (only the owner texts tenants)
st.subheader(f"3 · Texts to approve ({len(day.to_approve)})")
st.caption("You are the only one who texts tenants. Approve, send it from the company phone, then mark it sent.")
for d in day.to_approve:
    with st.container(border=True):
        st.caption(esc(f"{d['lease_id']} · {KIND.get(d['kind'], d['kind'])} · {money(d['balance'])}"
                       + (" · Spanish" if d["language"] == "es" else "")))
        st.markdown(esc(f"\"{d['english']}\""))
        if d["language"] == "es":
            st.caption(esc(f"Sent in Spanish: {d['text']}"))
        if st.button("Approve", key=f"a-{d['draft_id']}", type="primary"):
            act(approve_draft, store, OWNER, d["draft_id"])

if day.to_send:
    st.subheader(f"Approved, to send ({len(day.to_send)})")
    for d in day.to_send:
        with st.container(border=True):
            st.caption(f"{d['lease_id']} · send from the company phone")
            st.code(d["text"], language=None, wrap_lines=True)
            if st.button("I sent it", key=f"s-{d['draft_id']}"):
                act(mark_sent, store, OWNER, d["draft_id"])

# ------------------------------------------------------------------ staff
with st.container(border=True):
    st.markdown("**Staff is handling** (nothing for you here)")
    parts = [f"**{n}** {STAFF.get(k, k.replace('_', ' '))}" for k, n in day.staff.items() if n]
    st.write(" · ".join(parts) if parts else "All staff queues are empty.")
