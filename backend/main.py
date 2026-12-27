"""The UnderCover backend."""

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException

from backend.store import BACKEND, DATA, db_path, seed, transaction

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


def claim_view(db: sqlite3.Connection, claim_id: str) -> Record:
    """Return a claim with where it stands."""
    row = find(db, "SELECT * FROM claims WHERE claim_id = ?", claim_id)
    return {**json.loads(row["record"]), "status": row["status"]}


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


@app.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording() -> dict[str, str]:
    """Return the policy wording."""
    return {"text": (DATA / "policy_wording.md").read_text(encoding="utf-8")}


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> dict[str, str]:
    """Return the agent's instructions."""
    return {"text": (BACKEND / "instructions.md").read_text(encoding="utf-8")}
