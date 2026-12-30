"""The operations on the agent's runs and their to-do lists."""

import sqlite3

from fastapi import APIRouter, HTTPException

from backend.claims import Record, fail, find, now, pay
from backend.models import NewRun, RunResult, Todo, Todos
from backend.store import transaction

router = APIRouter(prefix="/api/runs")

# What a claim's status must be before an item about it can be ticked off.
SETTLED = {
    "done": ["decided", "waiting_for_sign_off"],
    "left_for_handler": ["left_for_handler"],
}


def run_view(db: sqlite3.Connection, run_id: int) -> Record:
    """Return a run with its to-do list."""
    run = find(db, "SELECT * FROM runs WHERE run_id = ?", run_id)
    todos = db.execute(
        "SELECT content, claim_id, status FROM todos WHERE run_id = ?"
        " ORDER BY position",
        (run_id,),
    ).fetchall()
    return {**dict(run), "todos": [dict(todo) for todo in todos]}


def check_running(db: sqlite3.Connection, run_id: int) -> None:
    """Refuse a change to a run that is over."""
    run = find(db, "SELECT status FROM runs WHERE run_id = ?", run_id)
    if run["status"] != "running":
        raise HTTPException(409, f"Run {run_id} is {run['status']}")


def check_todo(db: sqlite3.Connection, todo: Todo) -> None:
    """Refuse an item that the record of its claim contradicts."""
    if todo.claim_id is None:
        return
    query = "SELECT status FROM claims WHERE claim_id = ?"
    status = find(db, query, todo.claim_id)["status"]
    if status not in SETTLED.get(todo.status, [status]):
        raise HTTPException(
            409, f"{todo.claim_id} is {status}, so its item can't be {todo.status}"
        )


def clear_up(db: sqlite3.Connection) -> None:
    """Settle what a run that was killed left behind."""
    db.execute(
        """UPDATE runs SET status = 'stopped', finished_at = ?,
            summary = 'The run was cut off before it finished.'
        WHERE status = 'running'""",
        (now(),),
    )
    in_progress = db.execute(
        "SELECT claim_id FROM claims WHERE status = 'in_progress'"
    ).fetchall()
    for claim in in_progress:
        fail(db, claim["claim_id"], "clear-up", "The agent was cut off.")
    unpaid = db.execute(
        """SELECT claim_id, payout_cents
        FROM decisions JOIN claims USING (claim_id) LEFT JOIN payments USING (claim_id)
        WHERE decision = 'approve' AND status = 'decided' AND paid_at IS NULL"""
    ).fetchall()
    for claim in unpaid:
        pay(db, claim["claim_id"], claim["payout_cents"])


@router.post("", operation_id="create_run")
def create_run(run: NewRun) -> Record:
    """Start a run on the queue, after settling what a cut-off run left behind."""
    with transaction() as db:
        clear_up(db)
        run_id = db.execute(
            """INSERT INTO runs (status, cap, started_at)
            VALUES ('running', ?, ?) RETURNING run_id""",
            (run.cap, now()),
        ).fetchone()[0]
        return run_view(db, run_id)


@router.get("/latest", operation_id="get_latest_run")
def get_latest_run() -> Record | None:
    """Return the latest run with its to-do list, or null before the first."""
    with transaction() as db:
        run_id = db.execute("SELECT MAX(run_id) FROM runs").fetchone()[0]
        return run_view(db, run_id) if run_id else None


@router.put("/{run_id}/todos", operation_id="write_todos")
def write_todos(run_id: int, todos: Todos) -> Record:
    """Replace the to-do list of a run in progress."""
    with transaction() as db:
        check_running(db, run_id)
        for todo in todos.todos:
            check_todo(db, todo)
        db.execute("DELETE FROM todos WHERE run_id = ?", (run_id,))
        db.executemany(
            "INSERT INTO todos VALUES (?, ?, ?, ?, ?)",
            [
                (run_id, position, todo.content, todo.claim_id, todo.status)
                for position, todo in enumerate(todos.todos)
            ],
        )
        return run_view(db, run_id)


@router.post("/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, result: RunResult) -> Record:
    """Record how a run ended and its summary."""
    with transaction() as db:
        check_running(db, run_id)
        db.execute(
            "UPDATE runs SET status = ?, summary = ?, finished_at = ? WHERE run_id = ?",
            (result.status, result.summary, now(), run_id),
        )
        return run_view(db, run_id)
