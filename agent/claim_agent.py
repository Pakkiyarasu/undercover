"""The claim agent, which works one claim from a clean start."""

import json
from typing import Any, Literal, NamedTuple

import httpx
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool, tool

from agent.api import RefusedError, backend, describe, get, post
from agent.model import model

MAX_GRAPH_STEPS = 80


class Outcome(NamedTuple):
    """How work on a claim ended, with a line that reports it."""

    decided: bool
    line: str


def submit(client: httpx.Client, path: str, body: dict[str, Any]) -> str:
    """Send a decision or a payment, and tell the model if the backend refuses it."""
    try:
        claim = post(client, path, body)
    except RefusedError as error:
        return str(error)
    return json.dumps({key: claim[key] for key in ("status", "decision", "payment")})


def claim_tools(client: httpx.Client, claim: dict[str, Any]) -> list[BaseTool]:
    """Return the tools for one claim, which reach no other claim."""
    path = f"/api/claims/{claim['claim_id']}"

    @tool
    def read_claim() -> str:
        """Read the claim: the customer's story, the items and the documents."""
        return json.dumps(get(client, path))

    @tool
    def read_policy() -> str:
        """Read the customer's policy: the plan and its limits, add-ons and trip."""
        return json.dumps(get(client, f"/api/policies/{claim['policy_id']}"))

    @tool
    def read_claim_history() -> str:
        """Read the customer's earlier claims."""
        return json.dumps(get(client, f"/api/customers/{claim['customer_id']}"))

    @tool
    def list_sections() -> str:
        """List the sections of the policy wording and the claims manual."""
        return json.dumps(get(client, "/api/sections"))

    @tool(response_format="content_and_artifact")
    def read_section(
        document: Literal["policy_wording", "claims_manual"], section: int
    ) -> tuple[str, str | None]:
        """Read one section of the policy wording or the claims manual."""
        try:
            found = get(client, f"/api/sections/{document}/{section}")
        except RefusedError as error:
            return str(error), None
        name = document.replace("_", " ").capitalize()
        return found["text"], f"{name}, section {section}: {found['title']}"

    @tool
    def decide_claim(
        decision: Literal["approve", "decline", "refer"],
        payout: float,
        reason: str,
        policy_section: int,
    ) -> str:
        """Record the decision on the claim. This can be done once.

        Args:
            decision: approve, decline or refer.
            payout: the amount to pay in US dollars, or 0 to decline or refer.
            reason: two or three sentences that explain the decision.
            policy_section: the number of the wording's section that decided it.
        """
        body = {
            "decision": decision,
            "payout": payout,
            "reason": reason,
            "policy_section": policy_section,
        }
        return submit(client, f"{path}/decision", body)

    @tool
    def pay_claim(amount: float) -> str:
        """Pay the approved payout, in US dollars."""
        return submit(client, f"{path}/payment", {"amount": amount})

    return [
        read_claim,
        read_policy,
        read_claim_history,
        list_sections,
        read_section,
        decide_claim,
        pay_claim,
    ]


def steps(message: BaseMessage) -> list[dict[str, str]]:
    """Describe a message as steps for the dashboard."""
    if isinstance(message, ToolMessage) and message.artifact:
        return [{"kind": "reading", "title": message.artifact, "content": message.text}]
    if not isinstance(message, AIMessage):
        title = message.name or message.type
        return [{"kind": "tool_result", "title": title, "content": message.text}]
    said = [{"kind": "message", "title": "UnderCover Agent", "content": message.text}]
    calls = [
        {
            "kind": "tool_call",
            "title": call["name"],
            "content": json.dumps(call["args"]),
        }
        for call in message.tool_calls
    ]
    return (said if message.text else []) + calls


def add_step(
    client: httpx.Client, claim_id: str, thread_id: str, step: dict[str, str]
) -> None:
    """Record a step on the backend, for the dashboard to show."""
    post(client, f"/api/claims/{claim_id}/steps", {"thread_id": thread_id} | step)


def work(
    client: httpx.Client, claim: dict[str, Any], thread_id: str, llm: BaseChatModel
) -> None:
    """Work a claim, recording each step as it happens."""
    claim_id = claim["claim_id"]
    instructions = get(client, "/api/instructions")["claim"]
    agent = create_agent(
        llm, tools=claim_tools(client, claim), system_prompt=instructions
    )
    updates = agent.stream(
        {"messages": [{"role": "user", "content": f"Work claim {claim_id}."}]},
        config={
            "configurable": {"thread_id": thread_id},
            "recursion_limit": MAX_GRAPH_STEPS,
        },
        stream_mode="updates",
    )
    for update in updates:
        messages = [m for node in update.values() for m in node["messages"]]
        for step in [step for message in messages for step in steps(message)]:
            add_step(client, claim_id, thread_id, step)


def settle(client: httpx.Client, claim_id: str, thread_id: str, reason: str) -> None:
    """Fail a claim left undecided, or pay one left approved but unpaid."""
    path = f"/api/claims/{claim_id}"
    claim = get(client, path)
    if claim["status"] == "in_progress":
        post(client, f"{path}/failure", {"thread_id": thread_id, "reason": reason})
    elif (
        claim["status"] == "decided"
        and claim["decision"]["decision"] == "approve"
        and not claim["payment"]
    ):
        post(client, f"{path}/payment", {"amount": claim["decision"]["payout"]})
        content = "The agent stopped before it paid the claim, so it was paid here."
        stopped = {"kind": "stopped", "title": "Stopped", "content": content}
        add_step(client, claim_id, thread_id, stopped)


def report(claim: dict[str, Any], reason: str) -> Outcome:
    """Report how work on a claim ended, from its record on the backend."""
    claim_id, decision = claim["claim_id"], claim["decision"]
    if decision is None:
        left = claim["status"] == "left_for_handler"
        where = "left for a handler" if left else "back in the queue"
        return Outcome(False, f"{claim_id}: failed, {where}. {reason}")
    line = f"{claim_id}: {decision['decision']}"
    if decision["decision"] == "approve":
        paid = "paid" if claim["payment"] else "waiting for sign-off"
        line += f", ${decision['payout']:,.2f}, {paid}"
    return Outcome(True, line)


def attempt(
    client: httpx.Client, claim_id: str, thread_id: str, llm: BaseChatModel
) -> Outcome:
    """Work a waiting claim and settle it, however the work ends."""
    claim = post(client, f"/api/claims/{claim_id}/start")
    reason = "The agent was cut off."
    try:
        work(client, claim, thread_id, llm)
        reason = "The agent stopped before it decided the claim."
    except Exception as error:  # Any failure here is the claim's, not the run's.
        reason = describe(error)
    finally:
        settle(client, claim_id, thread_id, reason)
    return report(get(client, f"/api/claims/{claim_id}"), reason)


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> Outcome:
    """Run a claim agent on one waiting claim and report how it ended."""
    try:
        with backend() as client:
            return attempt(client, claim_id, thread_id, llm or model())
    except Exception as error:  # The claim couldn't be started or settled.
        return Outcome(False, f"{claim_id}: failed. {describe(error)}")
