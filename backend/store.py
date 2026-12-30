"""The UnderCover database."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).parent
DATA = BACKEND.parent / "data"

SCHEMA = """
CREATE TABLE claims (
    claim_id TEXT PRIMARY KEY, status TEXT NOT NULL, record TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE policies (policy_id TEXT PRIMARY KEY, record TEXT NOT NULL);
CREATE TABLE customers (customer_id TEXT PRIMARY KEY, record TEXT NOT NULL);
CREATE TABLE handlers (
    handler_id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL
);
CREATE TABLE settings (payout_approval_limit_cents INTEGER NOT NULL);
CREATE TABLE steps (
    step_id INTEGER PRIMARY KEY, claim_id TEXT NOT NULL, thread_id TEXT NOT NULL,
    kind TEXT NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE decisions (
    claim_id TEXT PRIMARY KEY, decision TEXT NOT NULL, payout_cents INTEGER NOT NULL,
    reason TEXT NOT NULL, policy_section INTEGER NOT NULL, decided_at TEXT NOT NULL
);
CREATE TABLE sign_offs (
    claim_id TEXT PRIMARY KEY, handler_id TEXT NOT NULL, signed_off_at TEXT NOT NULL
);
CREATE TABLE payments (
    claim_id TEXT PRIMARY KEY, amount_cents INTEGER NOT NULL, paid_at TEXT NOT NULL
);
CREATE TABLE runs (
    run_id INTEGER PRIMARY KEY, status TEXT NOT NULL, cap INTEGER, summary TEXT,
    started_at TEXT NOT NULL, finished_at TEXT
);
CREATE TABLE todos (
    run_id INTEGER NOT NULL, position INTEGER NOT NULL, content TEXT NOT NULL,
    claim_id TEXT, status TEXT NOT NULL, PRIMARY KEY (run_id, position)
)
"""
TABLES = [
    "claims",
    "policies",
    "customers",
    "handlers",
    "settings",
    "steps",
    "decisions",
    "sign_offs",
    "payments",
    "runs",
    "todos",
]
CUSTOMER_FIELDS = ["customer_id", "name", "customer_since", "previous_claims"]


def db_path() -> Path:
    """Return the database file, which UNDERCOVER_DB can override."""
    return Path(os.getenv("UNDERCOVER_DB", str(BACKEND / "undercover.db")))


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """Open the database for one transaction, which rolls back on an error."""
    db = sqlite3.connect(db_path(), isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.execute("COMMIT")
    finally:
        db.close()


def load(name: str) -> Any:
    """Read one of the business data files."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def seed() -> None:
    """Reset the database to the records in data/."""
    plans = {plan["plan"]: plan for plan in load("plans.json")["plans"]}
    claims = [
        (claim["claim_id"], "waiting", json.dumps(claim))
        for claim in load("claims.json")
    ]
    policies = [
        (
            policy["policy_id"],
            json.dumps({**policy, "plan_limits": plans[policy["plan"]]}),
        )
        for policy in load("policies.json")
    ]
    customers = [
        (
            customer["customer_id"],
            json.dumps({field: customer[field] for field in CUSTOMER_FIELDS}),
        )
        for customer in load("customers.json")
    ]
    handlers = [(h["handler_id"], h["name"], h["role"]) for h in load("handlers.json")]
    limit = round(load("company.json")["payout_approval_limit"] * 100)

    with transaction() as db:
        for table in TABLES:
            db.execute(f"DROP TABLE IF EXISTS {table}")
        for statement in SCHEMA.split(";"):
            db.execute(statement)
        db.executemany(
            "INSERT INTO claims (claim_id, status, record) VALUES (?, ?, ?)", claims
        )
        db.executemany("INSERT INTO policies VALUES (?, ?)", policies)
        db.executemany("INSERT INTO customers VALUES (?, ?)", customers)
        db.executemany("INSERT INTO handlers VALUES (?, ?, ?)", handlers)
        db.execute("INSERT INTO settings VALUES (?)", (limit,))
