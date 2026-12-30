import json

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agent import __main__ as command
from agent import main
from backend.main import app
from backend.store import seed

CLAIM = "/api/claims/CLM-1001"
REASON = "The delay is covered."


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


def call(name, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": name}])


def decide(decision, payout):
    return call(
        "decide_claim",
        decision=decision,
        payout=payout,
        reason=REASON,
        policy_section=3,
    )


def stub(*replies):
    return StubModel(messages=iter(replies))


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))
    seed()
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    return TestClient(app)


def test_approve_and_pay(client):
    reads = ["read_claim", "read_policy", "read_claim_history", "list_sections"]
    llm = stub(
        *[call(name) for name in reads],
        decide("approve", 420),
        call("pay_claim", amount=420),
        AIMessage(content="Approved and paid."),
    )
    assert main.run("CLM-1001", "thread-1", llm) == "Approved and paid."

    claim = client.get(CLAIM).json()
    assert claim["status"] == "decided"
    assert claim["decision"]["reason"] == REASON
    assert claim["payment"]["amount"] == 420

    steps = client.get(f"{CLAIM}/steps").json()
    names = [*reads, "decide_claim", "pay_claim"]
    assert [s["title"] for s in steps if s["kind"] == "tool_call"] == names
    assert [s["title"] for s in steps if s["kind"] == "tool_result"] == names
    assert steps[-1]["kind"] == "message"
    assert {s["thread_id"] for s in steps} == {"thread-1"}
    results = [s["content"] for s in steps if s["kind"] == "tool_result"]
    assert json.loads(results[1])["policy_id"] == "POL-2001"
    assert json.loads(results[2])["customer_id"] == "CUS-3001"


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_decline_and_refer(client, decision):
    main.run("CLM-1001", "t", stub(decide(decision, 0), AIMessage(content="Done.")))
    claim = client.get(CLAIM).json()
    assert claim["decision"]["decision"] == decision
    assert claim["payment"] is None


def test_the_agent_cannot_pay_over_the_limit(client):
    llm = stub(
        decide("approve", 2000),
        call("pay_claim", amount=2000),
        AIMessage(content="It waits for sign-off."),
    )
    main.run("CLM-1001", "t", llm)
    claim = client.get(CLAIM).json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["payment"] is None
    refusal = client.get(f"{CLAIM}/steps").json()[-2]["content"]
    assert refusal.startswith("Refused:")
    assert "sign-off" in refusal


def test_each_section_read_is_a_reading_step(client):
    llm = stub(
        call("read_section", document="claims_manual", section=9),
        call("read_section", document="claims_manual", section=99),
        decide("refer", 0),
        AIMessage(content="Referred."),
    )
    main.run("CLM-1001", "t", llm)
    steps = client.get(f"{CLAIM}/steps").json()
    (reading,) = [s for s in steps if s["kind"] == "reading"]
    assert reading["title"] == "Claims manual, section 9: Repeat claims"
    assert "third claim within any 12 month period" in reading["content"]
    assert "## 10" not in reading["content"]
    assert "Refused:" in steps[3]["content"]


def test_steps_are_saved_while_the_agent_works(client):
    seen = []

    def replies():
        yield call("read_claim")
        seen.extend(client.get(f"{CLAIM}/steps").json())
        yield decide("decline", 0)
        yield AIMessage(content="Done.")

    main.run("CLM-1001", "t", StubModel(messages=replies()))
    assert [step["kind"] for step in seen] == ["tool_call", "tool_result"]


def test_an_undecided_claim_goes_back_to_waiting(client, monkeypatch, capsys):
    monkeypatch.setattr(main, "model", lambda: stub(AIMessage(content="Not sure.")))
    assert command.cli(["CLM-1001"]) == 1
    assert "stopped without a decision" in capsys.readouterr().out
    assert client.get(CLAIM).json()["status"] == "waiting"
    assert client.get(f"{CLAIM}/steps").json()[-1]["kind"] == "stopped"


def test_the_queue_runs_in_order_past_a_failure(client, monkeypatch, capsys):
    client.post(f"{CLAIM}/start")
    worked = []

    def fail_on_the_second(claim_id, thread_id):
        worked.append(claim_id)
        if claim_id == "CLM-1002":
            raise httpx.ConnectError("offline")
        llm = stub(decide("approve", 50), call("pay_claim", amount=50), AIMessage("."))
        return run(claim_id, thread_id, llm)

    run = main.run
    monkeypatch.setattr(main, "run", fail_on_the_second)
    assert command.cli([]) == 1
    assert worked == [f"CLM-{number}" for number in range(1002, 1026)]
    out = capsys.readouterr().out
    assert "CLM-1002: failed, ConnectError: offline" in out
    assert "CLM-1003: approve, $50.00, paid" in out
    assert "23 of 24 claims worked" in out


def test_a_model_error_puts_the_claim_back(client):
    with pytest.raises(RuntimeError):
        main.run("CLM-1001", "t", stub())
    assert client.get(CLAIM).json()["status"] == "waiting"


def test_a_model_error_after_approval_still_pays_once(client):
    with pytest.raises(RuntimeError):
        main.run("CLM-1001", "t", stub(decide("approve", 420)))
    claim = client.get(CLAIM).json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420
    assert "so it was paid here" in client.get(f"{CLAIM}/steps").json()[-1]["content"]


def test_a_model_error_over_the_limit_pays_nothing(client):
    with pytest.raises(RuntimeError):
        main.run("CLM-1001", "t", stub(decide("approve", 2000)))
    claim = client.get(CLAIM).json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["payment"] is None


def test_outcome_waiting_for_sign_off(client):
    main.run("CLM-1001", "t", stub(decide("approve", 2000), AIMessage(content=".")))
    assert command.outcome("CLM-1001") == "approve, $2,000.00, waiting for sign-off"


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert main.model().model_name == "openai/gpt-6-luna"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"
