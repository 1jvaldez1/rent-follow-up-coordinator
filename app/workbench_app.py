"""E8 Review Workbench screen (Streamlit).

Run:  streamlit run app/workbench_app.py

The screen only displays and calls rent_coordinator.workbench; every rule lives there and in
the store. It shows items beside their sources, shows no recommendation, and has no send button.
"""

from __future__ import annotations

import os
from datetime import date, datetime, time
from pathlib import Path

import streamlit as st

from rent_coordinator.case_engine import CaseEngine
from rent_coordinator.demo import DATA, ReviewPending, enter_labeled_candidates, load_november, outdated_data
from rent_coordinator.drafting import prepare_drafts
from rent_coordinator.extraction import extract_pending, pending_cases
from rent_coordinator.lease_extraction import extract_lease, lease_files, review_term
from rent_coordinator.rent_roll import TERMS, confirmed_terms
from rent_coordinator.message_intake import attach_by_hand, thread
from rent_coordinator.payment_intake import match_by_hand
from rent_coordinator.queues import daily_list, import_status, manual_queues
from rent_coordinator.store import Store, User
from rent_coordinator.workbench import (CANDIDATE_TYPES, DECISION_TYPES, NotAllowed, approve_draft, case_history,
                                        enter_candidate, mark_sent, record_decision, resolve_flag, review_candidate,
                                        upload_payments)

DB = Path(os.environ.get("RFC_DB", "rent_coordinator_demo.db"))

st.set_page_config(page_title="Rent Follow-Up Coordinator", layout="wide")


def get_store() -> Store:
    """One database connection per browser session, reused across reruns.

    Opening a new connection on every rerun leaves earlier ones open, and on Windows an open
    file cannot be deleted, so "Load demo data" failed there. The demo's clock follows the
    "As of" date, so imports and decisions are stamped on that day.
    """
    if "store" not in st.session_state:
        st.session_state.store = Store(
            str(DB), clock=lambda: datetime.combine(st.session_state.get("as_of", date(2026, 11, 30)), time(9)),
            any_thread=True)
    return st.session_state.store


def reset_store() -> Store:
    if "store" in st.session_state:
        st.session_state.store.close()
        del st.session_state["store"]
    DB.unlink(missing_ok=True)
    return get_store()


def money(x) -> str:
    return f"${x:,.0f}" if x is not None else "-"


# ------------------------------------------------------------------ sidebar
st.sidebar.title("Rent Follow-Up")
role = st.sidebar.radio("Signed in as", ["owner", "reviewer"], horizontal=True)
user = User(role, role)
as_of = st.sidebar.date_input("As of", value=date(2026, 11, 30), key="as_of")

if st.sidebar.button("Load demo data (resets)", help="Rebuilds the database from data/synthetic"):
    try:
        fresh = reset_store()
        load_november(fresh, as_of=as_of)
        prepare_drafts(fresh, as_of)
        st.sidebar.success("Demo data loaded")
    except PermissionError:
        st.sidebar.error("The database is open in another browser tab or program. Close it and try again.")
        st.stop()

store = get_store()
if not (date(2026, 11, 1) <= as_of <= date(2027, 3, 31)):
    st.sidebar.warning(f"As of {as_of} is outside the demo data (Nov 2026 onward). "
                       "The Case Engine will find nothing to change on that date.")
if not store.all("lease"):
    st.info("No data yet. Press **Load demo data** in the sidebar.")
    st.stop()
if (old := outdated_data(store)):
    st.warning(f"{old} Press **Load demo data** in the sidebar to rebuild it.")
    st.stop()

if st.sidebar.button("Run Case Engine and prepare drafts",
                     help="Applies the rules (R1 to R8), then drafts today's follow-up messages from the approved templates"):
    changed = CaseEngine(store).run(as_of)
    drafted = prepare_drafts(store, as_of)
    st.sidebar.write({**changed, "drafts_prepared": len(drafted.drafted)})

waiting = len(pending_cases(store))
if st.sidebar.button(f"Extract from new texts (GenAI): {waiting} thread(s)", disabled=waiting == 0,
                     help="Proposes candidates for review. Nothing changes a case until a person confirms it."):
    with st.spinner("Sending one thread at a time..."):
        rep = extract_pending(store)
    if rep.outage:
        st.sidebar.warning(f"GenAI service unavailable: {rep.outage}. Cases and the daily list still work; "
                           "enter candidates by hand from the case view.")
    if rep.cases_sent:
        st.sidebar.success(f"{len(rep.candidates)} candidate(s) from {len(rep.cases_sent)} thread(s) "
                           f"({rep.model}, {rep.prompt_version}). Review them in each case.")
    if rep.gated_off:
        langs = sorted({lang for _, lang in rep.gated_off})
        st.sidebar.info(f"Extraction is off for {', '.join(langs)} until this model and prompt pass the "
                        f"labeled test (C8). {len(rep.gated_off)} thread(s) wait in Manual queues.")
    if rep.refused:
        st.sidebar.error(f"{len(rep.refused)} reply(ies) refused by the format check; see the audit log.")

if st.sidebar.button("Demo: enter the labeled candidates",
                     help="Demo shortcut. Enters the hand-labeled candidates from data/synthetic/answer_key_threads.csv "
                          "through the normal manual entry, as the signed-in user, tagged 'demo answer key' in the "
                          "audit log. Stands in for extraction plus review. Then run the Case Engine."):
    try:
        added = enter_labeled_candidates(store, user)
        st.sidebar.success(f"{added} labeled candidate(s) entered. Now press Run Case Engine and prepare drafts."
                           if added else "Nothing to add: every labeled candidate is already in.")
    except ReviewPending as e:
        st.sidebar.warning(f"{e.waiting} candidate(s) from Extract are waiting for review. Use one path: confirm "
                           "them in each case, or press Load demo data and use this button without Extract.")

st.sidebar.markdown("**Payments arriving**")
uploaded = st.sidebar.file_uploader("Zelle export (CSV)", type="csv", key="pay-upload",
                                    help="Same columns as the bank's Zelle export. Rows already imported are skipped. "
                                         "Demo file: data/synthetic/demo_payments_2026-11-30.csv")
if st.sidebar.button("Import payments", disabled=uploaded is None):
    try:
        rep = upload_payments(store, uploaded.name, uploaded.getvalue(), as_of)
        st.sidebar.success(f"{rep.matched} matched, {rep.unmatched} to the unmatched queue, "
                           f"{rep.skipped_repeats} already imported. Case Engine run and drafts prepared.")
    except ValueError as e:
        st.sidebar.error(f"Refused: {e}. Nothing was imported.")

status = import_status(store, as_of)
st.sidebar.caption(f"Latest payment import: {status['latest_import'] or 'none'}"
                   + ("  **(stale)**" if status["stale"] else ""))
st.sidebar.caption("This system never contacts tenants. Approved messages are sent by the owner from the company phone.")


def esc(text: str) -> str:
    """Streamlit reads text between two $ signs as math; amounts must show as written."""
    return text.replace("$", r"\$")


def act(fn, *args, **kwargs):
    """Run a workbench action and show the result; refusals are already in the audit log."""
    try:
        fn(*args, **kwargs)
        st.success("Saved")
        st.rerun()
    except NotAllowed as e:
        st.error(f"Refused: {e}. The attempt is recorded in the audit log.")
    except Exception as e:  # noqa: BLE001 - show any store refusal to the user
        st.error(f"Refused: {e}")


tab_list, tab_case, tab_queues, tab_leases, tab_audit = st.tabs(
    ["Daily list", "Case", "Manual queues", "Leases", "Audit log"])

# ------------------------------------------------------------------ daily list (E7)
with tab_list:
    items = daily_list(store, as_of)
    st.subheader(f"Daily follow-up list: {len(items)} cases")
    st.dataframe([{"Case": i.case_id, "State": i.state, "Balance": money(i.balance),
                   "Days overdue": i.days_overdue, "Follow-up": i.follow_up_date or "",
                   "Why it is listed": "; ".join(i.why)} for i in items],
                 width="stretch", hide_index=True)

# ------------------------------------------------------------------ one case
with tab_case:
    case_ids = [c.rid for c in store.all("case")]
    # The selection is kept under a fixed key. An earlier version passed the top of the daily list as
    # the default; when a run changed the list, Streamlit reset the box and silently showed another case.
    if st.session_state.get("case_select") not in case_ids:
        listed = [i.case_id for i in daily_list(store, as_of)]
        st.session_state.case_select = listed[0] if listed else case_ids[0]
    cid = st.selectbox("Case", case_ids, key="case_select")
    case = store.get("case", cid)
    lease = store.get("lease", case.body["lease_id"])
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("State", case.status)
    c2.metric("Balance", money(case.body["balance"]))
    c3.metric("Rent due", money(case.body["amount_due"]))
    c4.metric("Follow-up", case.body.get("follow_up_date") or "-")
    c5.metric("Late fees accrued", money(case.body.get("late_fees_accrued", 0)),
              help="$50 on the late date, then $5 a day until paid in full. Not added to the balance: "
                   "the owner charges or waives them as a decision.")
    st.caption(f"Lease {lease.rid} · Unit {lease.body.get('unit_id')} · Tenant {lease.body.get('tenant_id')} "
               f"· Language {lease.body.get('language')} · Due {case.body['due_date']}, late on {case.body['late_on']}")

    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.markdown("#### Messages")
            st.caption("Texts and call notes from this tenant: the source of every candidate.")
            msgs = thread(store, lease.rid)
            if not msgs:
                st.caption("No messages for this tenant.")
            for m in msgs:
                who = "Tenant" if m.body["sender"] == "tenant" else "Owner"
                st.markdown(esc(f"`{m.rid}` · {m.body['time'][:16].replace('T', ' ')} · {who} · {m.body['channel']}  \n> {m.body['text']}"))
        with st.container(border=True):
            st.markdown("#### Payments")
            st.dataframe([{"Payment": a["payment_id"], "Date": a["date"], "Applied": money(a["amount"])}
                          for a in case.body.get("allocations", [])], hide_index=True, width="stretch")

    with right:
        with st.container(border=True):
            st.markdown("#### Candidates")
            st.caption("What the model proposed, or a person entered. Nothing changes the case until it is confirmed.")
            cands = [c for c in store.all("candidate") if c.body.get("case_id") == cid]
            if not cands:
                st.caption("No candidates for this case.")
            for c in cands:
                b = c.body
                st.markdown(esc(f"`{c.rid}` · **{b['type']}** · {c.status}  \n"
                            f"amount {money(b.get('amount'))} · date {b.get('date') or '-'} · from {', '.join(b['message_ids'])}"
                            + (f"  \n_{b['note']}_" if b.get("note") else "")
                            + (f"  \nProposed by {b['model']} ({b['prompt_version']}) from: \"{b.get('evidence', '')}\""
                               if b.get("source") == "genai" else "")))
                if c.status == "Candidate":
                    k1, k2 = st.columns(2)
                    if k1.button("Confirm", key=f"conf-{c.rid}"):
                        act(review_candidate, store, user, c.rid, "confirm")
                    if k2.button("Reject", key=f"rej-{c.rid}"):
                        act(review_candidate, store, user, c.rid, "reject")
                    with st.expander("Correct"):
                        amt = st.number_input("Amount", value=float(b.get("amount") or 0), key=f"amt-{c.rid}")
                        when = st.text_input("Date (YYYY-MM-DD)", value=b.get("date") or "", key=f"dt-{c.rid}")
                        if st.button("Save correction", key=f"cor-{c.rid}"):
                            act(review_candidate, store, user, c.rid, "correct", {"amount": amt, "date": when or None})

            with st.expander("Enter a candidate by hand"):
                ctype = st.selectbox("Type", CANDIDATE_TYPES, key="m-type")
                mids = st.multiselect("Supporting message(s)", [m.rid for m in msgs], key="m-msgs")
                amt = st.number_input("Amount (0 if none)", min_value=0.0, step=25.0, key="m-amt")
                when = st.text_input("Date (YYYY-MM-DD, blank if none)", key="m-date")
                note = st.text_input("Note", key="m-note")
                if st.button("Save candidate"):
                    act(enter_candidate, store, user, cid, ctype, mids, amt or None, when or None, note)

        with st.container(border=True):
            st.markdown("#### Flags")
            flags = [f for f in store.all("flag") if f.body.get("case_id") == cid]
            if not flags:
                st.caption("No flags for this case.")
            for f in flags:
                st.markdown(esc(f"**{f.status}:** {f.body.get('message', f.body['reason'])}  \n`{f.rid}`"))
                if f.status == "Resolved" and f.body.get("resolution"):
                    st.caption(esc(f"Owner decided: {f.body['resolution']}"))
                if f.status == "Open":
                    note = st.text_input("Resolution note", key=f"fn-{f.rid}")
                    if st.button("Resolve flag (owner)", key=f"fr-{f.rid}"):
                        act(resolve_flag, store, user, f.rid, note)

        with st.container(border=True):
            st.markdown("#### Messages to the tenant")
            st.caption("Filled from the approved templates. Nothing is sent from here: the owner sends an "
                       "approved message from the company phone, then marks it sent.")
            drafts = sorted([d for d in store.all("draft") if d.body.get("case_id") == cid], key=lambda d: d.rid, reverse=True)
            if not drafts:
                st.caption("No drafts for this case.")
            for d in drafts:
                b = d.body
                kind = b.get("kind", "draft").replace("_", " ")
                st.markdown(esc(f"`{d.rid}` · **{kind}** · {d.status}  \n> {b.get('text', '')}"))
                if b.get("translation"):
                    st.caption(esc(f"English: {b['translation']}"))
                if b.get("edited"):
                    st.caption(esc(f"Edited by the owner. Template text was: {b.get('original_text')}"))
                if d.status == "Withdrawn":
                    st.caption(esc(f"Withdrawn: {b.get('withdrawn_reason')}"))
                if d.status == "Draft":
                    text = st.text_area("Edit before approving (optional)", value=b.get("text", ""), key=f"dt-{d.rid}")
                    if st.button("Approve (owner)", key=f"da-{d.rid}"):
                        act(approve_draft, store, user, d.rid, text if text != b.get("text") else None)
                if d.status == "Approved":
                    if st.button("Mark sent (owner)", key=f"ds-{d.rid}",
                                 help="Press after sending this text from the company phone"):
                        act(mark_sent, store, user, d.rid)

        with st.container(border=True):
            st.markdown("#### Owner decision")
            dtype = st.selectbox("Decision", DECISION_TYPES, key="d-type")
            d_amt = st.number_input("Amount (for a plan)", min_value=0.0, step=25.0, key="d-amt")
            d_when = st.text_input("Date (for grace or a plan)", key="d-date")
            d_note = st.text_input("Note", key="d-note")
            if st.button("Record decision (owner)"):
                act(record_decision, store, user, cid, dtype, d_note, d_amt or None, d_when or None)

    with st.expander("Case history"):
        st.dataframe([{k: e[k] for k in ("at", "actor", "action", "rtype", "rid", "outcome", "control", "reason")}
                      for e in case_history(store, cid)], hide_index=True, width="stretch")

# ------------------------------------------------------------------ manual queues
with tab_queues:
    queues = manual_queues(store)
    if not queues:
        st.caption("All queues are empty.")
    leases = [l.rid for l in store.all("lease", status="Current")]
    for kind, entries in queues.items():
        st.markdown(f"**{kind.replace('_', ' ').capitalize()}** ({len(entries)})")
        for q in entries:
            st.json(q, expanded=False)
            if kind == "unmatched_payment":
                target = st.selectbox("Attach to lease", leases, key=f"qp-{q['id']}")
                if st.button("Match payment", key=f"qpb-{q['id']}"):
                    act(match_by_hand, store, user, q["payment_id"], target)
            if kind == "unknown_number":
                target = st.selectbox("Attach to lease", leases, key=f"qm-{q['id']}")
                if st.button("Attach message", key=f"qmb-{q['id']}"):
                    act(attach_by_hand, store, user, q["message_id"], target)

# ------------------------------------------------------------------ leases (E1 lease intake, B6)
TERM_LABEL = {"rent": "Rent", "due_day": "Due day", "grace_days": "Grace days", "late_fee": "Late fee",
              "start_date": "Start date", "end_date": "End date"}
with tab_leases:
    st.caption("A new lease: GenAI proposes the six rent terms, each with the words of the lease it came from. "
               "Nothing is used until a person confirms all six (C2). The tenant's name and IDs are not sent.")
    files = lease_files(DATA)
    if not files:
        st.info("No lease files in data/synthetic/lease_scans.")
    else:
        source = st.selectbox("Lease file", [s for s, _ in files], key="lease-file")
        path = dict(files)[source]
        text = path.read_text(encoding="utf-8")
        lid = next((ln.split(":", 1)[1].strip() for ln in text.splitlines() if ln.startswith("Lease ID:")), None)
        left, right = st.columns([1, 1])
        with left:
            st.markdown("**Lease**")
            st.text(text)
        with right:
            if lid and store.get("lease", lid) is None:
                if st.button("Extract terms (GenAI)", key="lease-extract"):
                    with st.spinner("Reading the lease..."):
                        rep = extract_lease(store, None, path, source)
                    if rep.outage:
                        st.warning(f"GenAI service unavailable: {rep.outage}. Nothing was written.")
                    elif rep.gated_off:
                        st.info("Lease extraction is off for this model until it passes the evaluation (C8). "
                                "Run scripts/evaluate_leases.py.")
                    elif rep.refused:
                        st.error(f"Refused: {rep.refused}. Nothing was written.")
                    else:
                        st.success(f"{lid} registered. {len(rep.proposed)} term(s) proposed for review"
                                   + (f"; {len(rep.problems)} to enter by hand." if rep.problems else "."))
                        st.session_state[f"lease-problems-{lid}"] = rep.problems
            if lid and store.get("lease", lid) is not None:
                problems = st.session_state.get(f"lease-problems-{lid}", {})
                for t in TERMS:
                    rec = store.get("rent_term", f"{lid}:{t}")
                    st.markdown(esc(f"**{TERM_LABEL[t]}:** " + (
                        f"{rec.body['value']} · {rec.status}" if rec else "not proposed")))
                    if rec and rec.body.get("source", {}).get("quote"):
                        st.caption(esc(f"From the lease: \"{rec.body['source']['quote']}\""))
                    elif rec is None and problems.get(t):
                        st.caption(esc(f"Why: {problems[t]}"))
                    if rec is not None and rec.status == "Candidate":
                        c1, c2, c3 = st.columns([1, 2, 1])
                        if c1.button("Confirm", key=f"lt-ok-{lid}-{t}"):
                            act(review_term, store, user, lid, t, "confirm")
                        fixed = c2.text_input("Correct value", key=f"lt-v-{lid}-{t}", label_visibility="collapsed",
                                              placeholder="Correct value")
                        if c3.button("Correct", key=f"lt-fix-{lid}-{t}", disabled=not fixed):
                            act(review_term, store, user, lid, t, "correct", fixed)
                    elif rec is None:
                        c2, c3 = st.columns([3, 1])
                        entered = c2.text_input("Value", key=f"lt-e-{lid}-{t}", label_visibility="collapsed",
                                                placeholder="Enter from the lease")
                        if c3.button("Enter", key=f"lt-in-{lid}-{t}", disabled=not entered):
                            act(review_term, store, user, lid, t, "enter", entered)
                if confirmed_terms(store, lid) is not None:
                    st.success(f"All six terms confirmed. {lid} gets a case for each month from its start date (R1).")

# ------------------------------------------------------------------ audit
with tab_audit:
    refused_only = st.checkbox("Refused actions only")
    events = [e for e in store.audit() if not refused_only or e["outcome"] == "Refused"]
    st.caption(f"{len(events)} events (append-only)")
    st.dataframe([{k: e[k] for k in ("event_id", "at", "actor", "action", "rtype", "rid", "outcome", "control", "reason")}
                  for e in events[-500:]], hide_index=True, width="stretch")
