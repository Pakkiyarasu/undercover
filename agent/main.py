"""The UnderCover Agent."""

import json
import os
from typing import Any, Literal

import httpx
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool, tool
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv(override=True)

BACKEND_URL = "http://127.0.0.1:8000"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"
MAX_GRAPH_STEPS = 80
MAX_RETRIES = 12  # With backoff, long enough to outlast a per-minute rate limit.


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=10)


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or GPT-6 Luna by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        max_retries=MAX_RETRIES,
    )


def get(client: httpx.Client, path: str) -> Any:
    """Read from the backend."""
    return client.get(path).raise_for_status().json()


def post(client: httpx.Client, path: str, body: dict[str, Any] | None = None) -> Any:
    """Write to the backend."""
    return client.post(path, json=body).raise_for_status().json()


def refusal(response: httpx.Response) -> str:
    """Tell the model why the backend refused a request."""
    return f"Refused: {json.dumps(response.json()['detail'])}"


def submit(client: httpx.Client, path: str, body: dict[str, Any]) -> str:
    """Send a decision or a payment, and tell the model if the backend refuses it."""
    response = client.post(path, json=body)
    if response.is_client_error:
        return refusal(response)
    claim = response.raise_for_status().json()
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
        response = client.get(f"/api/sections/{document}/{section}")
        if response.is_client_error:
            return refusal(response), None
        found = response.raise_for_status().json()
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
) -> str:
    """Work a claim, recording each step as it happens, and return the last reply."""
    claim_id = claim["claim_id"]
    instructions = get(client, "/api/instructions")["text"]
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
    reply = ""
    for update in updates:
        messages = [m for node in update.values() for m in node["messages"]]
        for step in [step for message in messages for step in steps(message)]:
            add_step(client, claim_id, thread_id, step)
        reply = messages[-1].text
    return reply


def finish(client: httpx.Client, claim_id: str, thread_id: str) -> None:
    """Fail a claim left undecided, or pay one left approved but unpaid."""
    path = f"/api/claims/{claim_id}"
    claim = get(client, path)
    if claim["status"] == "in_progress":
        reason = "The agent stopped before it decided the claim."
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


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Run the agent on one waiting claim and return its final reply."""
    llm = llm or model()
    with backend() as client:
        claim = post(client, f"/api/claims/{claim_id}/start")
        try:
            return work(client, claim, thread_id, llm)
        finally:
            finish(client, claim_id, thread_id)
