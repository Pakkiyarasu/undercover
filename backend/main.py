"""The UnderCover backend."""

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, HTTPException

from backend.documents import contents, find_section
from backend.models import Decision, Payment, SignOff, Step
from backend.store import BACKEND, db_path, seed, transaction

Record = dict[str, Any]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Seed the database on the first start."""
    if not db_path().exists():
        seed()
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)


def find(db: sqlite3.Connection, query: str, key: str) -> sqlite3.Row:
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


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims() -> list[Record]:
    """List the claims in queue order."""
    with transaction() as db:
        rows = db.execute(
            """SELECT claims.claim_id, claims.status,
                claims.record ->> 'claim_type' AS claim_type,
                claims.record ->> 'summary' AS summary,
                claims.record ->> 'submitted_on' AS submitted_on,
                claims.record ->> 'amount_claimed' AS amount_claimed,
                customers.record ->> 'name' AS customer_name
            FROM claims JOIN customers
                ON customers.customer_id = claims.record ->> 'customer_id'
            ORDER BY claims.rowid"""
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str) -> Record:
    """Return one claim in full."""
    with transaction() as db:
        return claim_view(db, claim_id)


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str) -> Record:
    """Return a policy with its plan's limits."""
    with transaction() as db:
        row = find(db, "SELECT record FROM policies WHERE policy_id = ?", policy_id)
    return json.loads(row["record"])


@app.get("/api/customers/{customer_id}", operation_id="get_customer")
def get_customer(customer_id: str) -> Record:
    """Return a customer's name and claim history."""
    with transaction() as db:
        row = find(
            db, "SELECT record FROM customers WHERE customer_id = ?", customer_id
        )
    return json.loads(row["record"])


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers() -> list[Record]:
    """List the claims handlers."""
    with transaction() as db:
        rows = db.execute("SELECT * FROM handlers ORDER BY handler_id").fetchall()
    return [dict(row) for row in rows]


@app.get("/api/sections", operation_id="list_sections")
def list_sections() -> list[Record]:
    """List the sections of the policy wording and the claims manual."""
    return contents()


@app.get("/api/sections/{document}/{section}", operation_id="read_section")
def read_section(document: str, section: int) -> Record:
    """Return one section of the policy wording or the claims manual."""
    found = find_section(document, section)
    if found is None:
        raise HTTPException(404, f"{document} has no section {section}")
    return found


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> dict[str, str]:
    """Return the agent's instructions."""
    return {"text": (BACKEND / "instructions.md").read_text(encoding="utf-8")}


@app.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str) -> list[Record]:
    """List what the agent has done on a claim."""
    with transaction() as db:
        find(db, "SELECT claim_id FROM claims WHERE claim_id = ?", claim_id)
        rows = db.execute(
            "SELECT * FROM steps WHERE claim_id = ? ORDER BY step_id", (claim_id,)
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/claims/{claim_id}/steps", operation_id="add_step")
def add_step(claim_id: str, step: Step) -> dict[str, str]:
    """Record one step of the agent's work on a claim."""
    with transaction() as db:
        find(db, "SELECT claim_id FROM claims WHERE claim_id = ?", claim_id)
        db.execute(
            """INSERT INTO steps
                (claim_id, thread_id, kind, title, content, created_at)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (claim_id, step.thread_id, step.kind, step.title, step.content, now()),
        )
    return {"status": "ok"}


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str) -> Record:
    """Take a waiting claim to work on."""
    with transaction() as db:
        move(db, claim_id, "waiting", "in_progress")
        return claim_view(db, claim_id)


@app.post("/api/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str) -> Record:
    """Put a claim in progress back in the queue, undecided."""
    with transaction() as db:
        move(db, claim_id, "in_progress", "waiting")
        return claim_view(db, claim_id)


@app.post("/api/claims/{claim_id}/decision", operation_id="decide_claim")
def decide_claim(claim_id: str, decision: Decision) -> Record:
    """Record the decision on a claim in progress."""
    payout = cents(decision.payout)
    with transaction() as db:
        over_limit = payout > approval_limit(db)
        after = "waiting_for_sign_off" if over_limit else "decided"
        move(db, claim_id, "in_progress", after)
        db.execute(
            "INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?)",
            (
                claim_id,
                decision.decision,
                payout,
                decision.reason,
                decision.policy_section,
                now(),
            ),
        )
        return claim_view(db, claim_id)


@app.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: Payment) -> Record:
    """Pay the approved payout on a claim."""
    with transaction() as db:
        pay(db, claim_id, cents(payment.amount))
        return claim_view(db, claim_id)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, sign_off: SignOff) -> Record:
    """Sign off a payout over the approval limit and release the payment."""
    with transaction() as db:
        find(db, "SELECT name FROM handlers WHERE handler_id = ?", sign_off.handler_id)
        move(db, claim_id, "waiting_for_sign_off", "decided")
        db.execute(
            "INSERT INTO sign_offs VALUES (?, ?, ?)",
            (claim_id, sign_off.handler_id, now()),
        )
        pay(db, claim_id, cents(claim_view(db, claim_id)["decision"]["payout"]))
        return claim_view(db, claim_id)
