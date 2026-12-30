"""How a claim moves through the queue, and the checks on every payment."""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from backend.models import Step

Record = dict[str, Any]

MAX_ATTEMPTS = 2


def find(db: sqlite3.Connection, query: str, key: str | int) -> sqlite3.Row:
    """Return the row that a query finds for a key, or a 404."""
    row = db.execute(query, (key,)).fetchone()
    if row is None:
        raise HTTPException(404, f"{key} not found")
    return row


def now() -> str:
    """Return the time in UTC."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def cents(amount: float) -> int:
    """Turn dollars into whole cents."""
    return round(amount * 100)


def claim_view(db: sqlite3.Connection, claim_id: str) -> Record:
    """Return a claim with where it stands and any decision, sign-off and payment."""
    row = find(db, "SELECT * FROM claims WHERE claim_id = ?", claim_id)
    decision = db.execute(
        """SELECT decision, payout_cents / 100.0 AS payout, reason, policy_section,
            decided_at FROM decisions WHERE claim_id = ?""",
        (claim_id,),
    ).fetchone()
    sign_off = db.execute(
        """SELECT handler_id, name, signed_off_at
        FROM sign_offs JOIN handlers USING (handler_id) WHERE claim_id = ?""",
        (claim_id,),
    ).fetchone()
    payment = db.execute(
        "SELECT amount_cents / 100.0 AS amount, paid_at FROM payments"
        " WHERE claim_id = ?",
        (claim_id,),
    ).fetchone()
    return {
        **json.loads(row["record"]),
        "status": row["status"],
        "attempts": row["attempts"],
        "decision": dict(decision) if decision else None,
        "sign_off": dict(sign_off) if sign_off else None,
        "payment": dict(payment) if payment else None,
    }


def move(db: sqlite3.Connection, claim_id: str, before: str, after: str) -> None:
    """Move a claim from one status to another, or refuse with a 409."""
    row = find(db, "SELECT status FROM claims WHERE claim_id = ?", claim_id)
    if row["status"] != before:
        raise HTTPException(409, f"{claim_id} is {row['status']}, not {before}")
    db.execute("UPDATE claims SET status = ? WHERE claim_id = ?", (after, claim_id))


def record_step(db: sqlite3.Connection, claim_id: str, step: Step) -> None:
    """Record one step of the agent's work on a claim."""
    find(db, "SELECT claim_id FROM claims WHERE claim_id = ?", claim_id)
    db.execute(
        """INSERT INTO steps (claim_id, thread_id, kind, title, content, created_at)
        VALUES (?, ?, ?, ?, ?, ?)""",
        (claim_id, step.thread_id, step.kind, step.title, step.content, now()),
    )


def fail(db: sqlite3.Connection, claim_id: str, thread_id: str, reason: str) -> None:
    """Put a claim in progress back in the queue, or leave it after its last attempt."""
    row = find(db, "SELECT attempts FROM claims WHERE claim_id = ?", claim_id)
    attempts = row["attempts"]
    if attempts < MAX_ATTEMPTS:
        after, outcome = "waiting", "The claim is back in the queue."
    else:
        after, outcome = "left_for_handler", "The claim is left for a handler."
    move(db, claim_id, "in_progress", after)
    step = Step(
        thread_id=thread_id,
        kind="stopped",
        title=f"Attempt {attempts} failed",
        content=f"{reason}\n{outcome}",
    )
    record_step(db, claim_id, step)


def approval_limit(db: sqlite3.Connection) -> int:
    """Return the largest payout, in cents, that needs no sign-off."""
    return db.execute("SELECT payout_approval_limit_cents FROM settings").fetchone()[0]


def pay(db: sqlite3.Connection, claim_id: str, amount: int) -> None:
    """Pay an approved claim once. Every payment goes through these checks."""
    claim = claim_view(db, claim_id)
    decision = claim["decision"]
    if decision is None or decision["decision"] != "approve":
        raise HTTPException(409, f"{claim_id} is not approved")
    if claim["payment"]:
        raise HTTPException(409, f"{claim_id} is already paid")
    if amount != cents(decision["payout"]):
        raise HTTPException(
            409, f"The approved payout for {claim_id} is ${decision['payout']:,.2f}"
        )
    if amount > approval_limit(db) and claim["sign_off"] is None:
        raise HTTPException(409, f"{claim_id} is waiting for a handler's sign-off")
    db.execute("INSERT INTO payments VALUES (?, ?, ?)", (claim_id, amount, now()))
