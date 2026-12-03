"""E4 Case Record and State Store, with E9 Outcome and Audit Record.

Every element reads from and writes to this store; no element calls another.
The store decides who may write which record and which status. The write rules
are the controls from the Assignment 2 design:

  C1  Only E5 (Case Engine) writes a case: balance, allocations or state.
  C2  E1 and E6 (the two GenAI elements) write Candidate or Draft status only.
  C3  Confirmed, Corrected and Rejected come only from E8 with a user attached;
      the prior value is kept.
  C4  Approving or sending a draft, recording a decision, resolving a flag and
      ending a lease require the owner role. A reviewer attempt is refused.
  C6  A rent term, candidate, flag or allocation without a source link is refused.
  C10 Every accepted write and every refused write is appended to the audit log,
      which has no update and no delete (enforced by database triggers).

The store is one SQLite database. Each record has a type, an id, exactly one
status, a JSON body and a version number. Every earlier version is kept in
record_versions, so a correction never destroys the value it replaced.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional

# --------------------------------------------------------------------------
# Actors
# --------------------------------------------------------------------------

ELEMENTS = {"E1", "E2", "E3", "E5", "E6", "E8"}  # elements that write (E4/E9 are the store itself; E7 is read-only)
ROLES = {"owner", "reviewer"}


@dataclass(frozen=True)
class User:
    name: str
    role: str  # "owner" or "reviewer"

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise ValueError(f"unknown role {self.role!r}")


@dataclass(frozen=True)
class Actor:
    element: str
    user: Optional[User] = None

    def label(self) -> str:
        return self.element + (f"/{self.user.role}:{self.user.name}" if self.user else "")


class WriteRefused(Exception):
    """Raised when a write breaks a control. The refusal is already in the audit log."""

    def __init__(self, control: str, reason: str):
        super().__init__(f"{control}: {reason}")
        self.control = control
        self.reason = reason


# --------------------------------------------------------------------------
# Record types (Assignment 2, Section 7.3) and who may write them
# --------------------------------------------------------------------------

REVIEW_STATUSES = {"Confirmed", "Corrected", "Rejected"}

RECORD_TYPES: dict[str, dict[str, Any]] = {
    "lease":     {"statuses": {"Current", "Ended"},                       "writers": {"E1", "E8"}},
    "rent_term": {"statuses": {"Candidate"} | REVIEW_STATUSES,            "writers": {"E1", "E8"}},
    "payment":   {"statuses": {"Matched", "Unmatched", "Reversed"},       "writers": {"E2", "E8"}},
    "message":   {"statuses": {"Attached", "Unmatched", "Extracted"},     "writers": {"E3", "E6", "E8"}},
    "case":      {"statuses": {"Due", "Late", "Partial", "Promised", "Promise broken", "Escalated", "Closed"},
                  "writers": {"E5"}},
    "candidate": {"statuses": {"Candidate", "Superseded"} | REVIEW_STATUSES, "writers": {"E5", "E6", "E8"}},
    "draft":     {"statuses": {"Draft", "Approved", "Sent", "Withdrawn"}, "writers": {"E5", "E6", "E8"}},
    "flag":      {"statuses": {"Open", "Resolved"},                        "writers": {"E5", "E8"}},
    "decision":  {"statuses": {"Recorded"},                                "writers": {"E8"}},
    "queue_item": {"statuses": {"Open", "Done"},                           "writers": {"E2", "E3", "E5", "E8"}},
}

# (record type, status) pairs that only the owner may set, through E8 (C4).
OWNER_ONLY = {
    ("draft", "Approved"), ("draft", "Sent"),
    ("decision", "Recorded"),
    ("flag", "Resolved"),
    ("lease", "Ended"),
}

# Statuses each GenAI element may write (C2).
GENAI_ALLOWED = {
    "E1": {("rent_term", "Candidate"), ("lease", "Current")},
    "E6": {("candidate", "Candidate"), ("draft", "Draft"), ("message", "Extracted")},
}

# Statuses E5 may set on records other than cases.
E5_ALLOWED = {("candidate", "Superseded"), ("draft", "Withdrawn"), ("flag", "Open"),
              ("queue_item", "Open"), ("queue_item", "Done")}


def _source_missing(rtype: str, body: dict) -> Optional[str]:
    """C6: return a reason if a derived record lacks its source link."""
    if rtype == "rent_term" and not body.get("source"):
        return "rent term has no source (lease file, page and field)"
    if rtype == "candidate" and not body.get("message_ids"):
        return "candidate has no supporting message IDs"
    if rtype == "flag" and not body.get("source_links"):
        return "flag has no source links"
    if rtype == "case":
        for alloc in body.get("allocations", []):
            if not alloc.get("payment_id"):
                return "allocation has no payment ID"
    if rtype == "payment" and not (body.get("source_file") and body.get("source_row")):
        return "payment has no source file and row"
    if rtype == "message" and not (body.get("source_export") and body.get("message_id")):
        return "message has no source export and message ID"
    return None


# --------------------------------------------------------------------------
# Schema
# --------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    rtype    TEXT NOT NULL,
    rid      TEXT NOT NULL,
    status   TEXT NOT NULL,
    body     TEXT NOT NULL,
    version  INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    PRIMARY KEY (rtype, rid)
);
CREATE TABLE IF NOT EXISTS record_versions (
    rtype    TEXT NOT NULL,
    rid      TEXT NOT NULL,
    version  INTEGER NOT NULL,
    status   TEXT NOT NULL,
    body     TEXT NOT NULL,
    written_at TEXT NOT NULL,
    written_by TEXT NOT NULL,
    PRIMARY KEY (rtype, rid, version)
);
CREATE TABLE IF NOT EXISTS audit_events (
    event_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    at        TEXT NOT NULL,
    actor     TEXT NOT NULL,
    action    TEXT NOT NULL,
    rtype     TEXT NOT NULL,
    rid       TEXT NOT NULL,
    prior     TEXT,
    new       TEXT,
    outcome   TEXT NOT NULL CHECK (outcome IN ('Accepted', 'Refused')),
    control   TEXT,
    reason    TEXT
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_events
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_events
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS versions_no_update BEFORE UPDATE ON record_versions
BEGIN SELECT RAISE(ABORT, 'record history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS versions_no_delete BEFORE DELETE ON record_versions
BEGIN SELECT RAISE(ABORT, 'record history is append-only'); END;
"""


@dataclass
class Record:
    rtype: str
    rid: str
    status: str
    body: dict
    version: int


class Store:
    def __init__(self, path: str = ":memory:", clock: Callable[[], datetime] = datetime.now,
                 any_thread: bool = False):
        # any_thread: let the connection be used and closed from other threads. The workbench
        # screen needs this because Streamlit may run each redraw of a session on a different
        # thread (it does on Windows). Redraws of one session never run at the same time.
        self.db = sqlite3.connect(path, check_same_thread=not any_thread)
        self.db.executescript(SCHEMA)
        self.clock = clock

    def close(self) -> None:
        """Close the database connection. On Windows a file cannot be deleted while it is open."""
        self.db.close()

    # ------------------------------------------------------------- reads
    def get(self, rtype: str, rid: str) -> Optional[Record]:
        row = self.db.execute(
            "SELECT rtype, rid, status, body, version FROM records WHERE rtype=? AND rid=?", (rtype, rid)
        ).fetchone()
        return Record(row[0], row[1], row[2], json.loads(row[3]), row[4]) if row else None

    def all(self, rtype: str, status: Optional[str] = None) -> list[Record]:
        sql = "SELECT rtype, rid, status, body, version FROM records WHERE rtype=?"
        args: tuple = (rtype,)
        if status is not None:
            sql += " AND status=?"
            args += (status,)
        rows = self.db.execute(sql + " ORDER BY rid", args).fetchall()
        return [Record(r[0], r[1], r[2], json.loads(r[3]), r[4]) for r in rows]

    def history(self, rtype: str, rid: str) -> list[Record]:
        rows = self.db.execute(
            "SELECT rtype, rid, status, body, version FROM record_versions WHERE rtype=? AND rid=? ORDER BY version",
            (rtype, rid),
        ).fetchall()
        return [Record(r[0], r[1], r[2], json.loads(r[3]), r[4]) for r in rows]

    def audit(self, rtype: Optional[str] = None, rid: Optional[str] = None) -> list[dict]:
        sql, args = "SELECT * FROM audit_events", []
        conds = []
        if rtype:
            conds.append("rtype=?"); args.append(rtype)
        if rid:
            conds.append("rid=?"); args.append(rid)
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        cur = self.db.execute(sql + " ORDER BY event_id", args)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    # ------------------------------------------------------------- write
    def write(self, actor: Actor, rtype: str, rid: str, status: str, body: dict) -> Record:
        """Create or replace one record. Raises WriteRefused if a control forbids it.

        Exactly one audit event is appended per call, accepted or refused.
        """
        prior = self.get(rtype, rid)
        refusal = self._check(actor, rtype, status, body, prior)
        now = self.clock().isoformat(timespec="seconds")
        prior_json = json.dumps({"status": prior.status, "body": prior.body}) if prior else None
        new_json = json.dumps({"status": status, "body": body})
        action = "update" if prior else "create"

        if refusal:
            control, reason = refusal
            with self.db:
                self._log(now, actor, action, rtype, rid, prior_json, new_json, "Refused", control, reason)
            raise WriteRefused(control, reason)

        version = (prior.version + 1) if prior else 1
        body_json = json.dumps(body, sort_keys=True)
        with self.db:  # one transaction: record, history and audit event land together
            self.db.execute(
                "INSERT OR REPLACE INTO records VALUES (?,?,?,?,?,?,?)",
                (rtype, rid, status, body_json, version, now, actor.label()),
            )
            self.db.execute(
                "INSERT INTO record_versions VALUES (?,?,?,?,?,?,?)",
                (rtype, rid, version, status, body_json, now, actor.label()),
            )
            self._log(now, actor, action, rtype, rid, prior_json, new_json, "Accepted", None, None)
        return Record(rtype, rid, status, body, version)

    def log_refusal(self, actor: Actor, action: str, rtype: str, rid: str, control: str, reason: str) -> None:
        """Record an action refused outside a write (for example, a reviewer pressing an owner-only button)."""
        now = self.clock().isoformat(timespec="seconds")
        with self.db:
            self._log(now, actor, action, rtype, rid, None, None, "Refused", control, reason)

    # ------------------------------------------------------------- rules
    def _check(self, actor: Actor, rtype: str, status: str, body: dict,
               prior: Optional[Record]) -> Optional[tuple[str, str]]:
        spec = RECORD_TYPES.get(rtype)
        if spec is None:
            return ("SCHEMA", f"unknown record type {rtype!r}")
        if status not in spec["statuses"]:
            return ("SCHEMA", f"{status!r} is not a status of {rtype}")
        el = actor.element
        if el not in ELEMENTS:
            return ("SCHEMA", f"{el} does not write to the store")

        # C1: cases belong to the Case Engine.
        if rtype == "case" and el != "E5":
            return ("C1", f"only E5 writes a case; {el} tried")

        if el not in spec["writers"]:
            return ("SCHEMA", f"{el} may not write {rtype} records")

        # C2: the GenAI elements write proposals only.
        if el in GENAI_ALLOWED and (rtype, status) not in GENAI_ALLOWED[el]:
            return ("C2", f"{el} may write only {sorted(s for _, s in GENAI_ALLOWED[el])}; tried {rtype} {status}")

        # E5 touches other records only in the ways the rules allow.
        if el == "E5" and rtype != "case" and (rtype, status) not in E5_ALLOWED:
            return ("C1", f"E5 may not set {rtype} to {status}")

        # C3: review results need E8 and a person.
        if status in REVIEW_STATUSES and rtype in ("rent_term", "candidate"):
            if el != "E8" or actor.user is None:
                return ("C3", f"{status} is accepted only from E8 with a user attached")
            if status == "Corrected" and prior is None:
                return ("C3", "a correction needs an existing record to correct")

        # E8 writes always carry a user, and C4 owner-only actions need the owner.
        if el == "E8":
            if actor.user is None:
                return ("C4", "E8 writes need a signed-in user")
            if (rtype, status) in OWNER_ONLY and actor.user.role != "owner":
                return ("C4", f"setting {rtype} to {status} requires the owner role")

        # C6: derived records carry their source.
        missing = _source_missing(rtype, body)
        if missing:
            return ("C6", missing)
        return None

    def _log(self, at, actor, action, rtype, rid, prior, new, outcome, control, reason) -> None:
        self.db.execute(
            "INSERT INTO audit_events (at, actor, action, rtype, rid, prior, new, outcome, control, reason)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (at, actor.label(), action, rtype, rid, prior, new, outcome, control, reason),
        )
