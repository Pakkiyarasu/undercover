"""The queue agent, which plans a run and hands each claim to a claim agent."""

import json
from typing import Any, Literal, TypedDict
from uuid import uuid4

import httpx
from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import AgentMiddleware, after_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool, tool
from langgraph.runtime import Runtime

from agent import claim_agent
from agent.api import RefusedError, backend, describe, get, post, put
from agent.model import model

MAX_REMINDERS = 2
GRAPH_STEPS = 100
GRAPH_STEPS_PER_CLAIM = 20


class Item(TypedDict):
    """One item on the to-do list."""

    content: str
    claim_id: str | None
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


class QueueRun:
    """One run on the queue: its cap, and the claims it has started."""

    def __init__(self, client: httpx.Client, cap: int | None) -> None:
        """Start a run on the backend, which clears up after an earlier one."""
        self.client = client
        self.cap = cap
        self.path = f"/api/runs/{post(client, '/api/runs', {'cap': cap})['run_id']}"
        self.started: set[str] = set()
        self.reminders = 0

    def waiting(self) -> list[dict[str, Any]]:
        """Return the waiting claims, in queue order."""
        claims = get(self.client, "/api/claims")
        return [claim for claim in claims if claim["status"] == "waiting"]

    def room(self) -> int | None:
        """Return how many more claims the cap allows, or None for no cap."""
        return None if self.cap is None else self.cap - len(self.started)

    def missed(self) -> list[str]:
        """Return the waiting claims that this run should still work."""
        waiting = [claim["claim_id"] for claim in self.waiting()]
        again = [claim_id for claim_id in waiting if claim_id in self.started]
        new = [claim_id for claim_id in waiting if claim_id not in self.started]
        return again + new[: self.room()]

    def open_items(self) -> list[str]:
        """Return the to-do items that are not finished."""
        todos = get(self.client, "/api/runs/latest")["todos"]
        return [t["content"] for t in todos if t["status"] in {"to_do", "in_progress"}]

    def refusal(self, claim_id: str) -> str | None:
        """Say why a claim can't be worked now, if it can't."""
        if claim_id not in [claim["claim_id"] for claim in self.waiting()]:
            return f"Refused: {claim_id} is not waiting"
        if claim_id not in self.started and self.room() == 0:
            return f"Refused: this run is capped at {self.cap} claims"
        return None


def queue_tools(run: QueueRun) -> list[BaseTool]:
    """Return the queue agent's tools."""

    @tool
    def list_claims() -> str:
        """List the waiting claims, and how many more the cap allows."""
        fields = ["claim_id", "claim_type", "submitted_on", "amount_claimed", "summary"]
        claims = [{field: c[field] for field in fields} for c in run.waiting()]
        return json.dumps({"claims_left_in_cap": run.room(), "waiting": claims})

    @tool
    def write_todos(todos: list[Item]) -> str:
        """Replace the to-do list with this one, in order.

        Args:
            todos: every item on the list, with the id of the claim it is about,
                or null, and its status.
        """
        try:
            put(run.client, f"{run.path}/todos", {"todos": todos})
        except RefusedError as error:
            return str(error)
        return "The list is saved."

    @tool
    def work_claim(claim_id: str) -> str:
        """Hand one waiting claim to a claim agent, and return its report."""
        if refused := run.refusal(claim_id):
            return refused
        run.started.add(claim_id)
        line = claim_agent.run(claim_id, f"{claim_id}-{uuid4()}").line
        print(line, flush=True)
        return line

    return [list_claims, write_todos, work_claim]


def completion_check(run: QueueRun) -> AgentMiddleware[Any, Any]:
    """Send the agent back to work if it stops with claims or items left."""

    @after_agent(can_jump_to=["model"])
    def check(state: AgentState[Any], runtime: Runtime) -> dict[str, Any] | None:
        missed, items = run.missed(), run.open_items()
        if run.reminders == MAX_REMINDERS or not (missed or items):
            return None
        run.reminders += 1
        parts = ["The run isn't finished."]
        if missed:
            parts.append(f"Claims still to work: {', '.join(missed)}.")
        if items:
            parts.append(f"Items still open on your list: {'; '.join(items)}.")
        parts.append("Finish them, then reply with the summary of the whole run.")
        return {"messages": [HumanMessage(" ".join(parts))], "jump_to": "model"}

    return check


def work(run: QueueRun, llm: BaseChatModel) -> str:
    """Work the queue and return the agent's summary."""
    agent = create_agent(
        llm,
        tools=queue_tools(run),
        system_prompt=get(run.client, "/api/instructions")["queue"],
        middleware=[completion_check(run)],
    )
    cap = "Work every waiting claim."
    if run.cap is not None:
        cap = f"This run is capped at {run.cap} claims. Leave the rest waiting."
    result = agent.invoke(
        {"messages": [{"role": "user", "content": f"Run the queue. {cap}"}]},
        config={
            "recursion_limit": GRAPH_STEPS + GRAPH_STEPS_PER_CLAIM * len(run.missed()),
            "max_concurrency": 1,  # One claim at a time, even if it asks for several.
        },
    )
    return result["messages"][-1].text or "The agent gave no summary."


def run_queue(cap: int | None, llm: BaseChatModel | None = None) -> bool:
    """Run the queue agent once, and return whether it finished with nothing missed."""
    with backend() as client:
        run = QueueRun(client, cap)
        status, summary = "stopped", "The run was stopped before it finished."
        try:
            summary = work(run, llm or model())
            status = "finished"
        except Exception as error:  # Recorded on the run and reported below.
            summary = f"The run stopped early. {describe(error)}"
        finally:
            body = {"status": status, "summary": summary}
            post(client, f"{run.path}/finish", body)
        print(f"\n{summary}")
        missed = run.missed()
        if missed:
            print(f"Not worked: {', '.join(missed)}")
        return status == "finished" and not missed
