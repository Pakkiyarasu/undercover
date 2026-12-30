import json

import httpx
import pytest
from langchain_core.messages import AIMessage

from agent import claim_agent, model
from agent.tests.stubs import REASON, StubModel, call, decide, pays, say, stub

CLAIM = "/api/claims/CLM-1001"


def run(llm, claim_id="CLM-1001", thread_id="t"):
    return claim_agent.run(claim_id, thread_id, llm)


def test_approve_and_pay(client):
    reads = ["read_claim", "read_policy", "read_claim_history", "list_sections"]
    llm = stub(
        *[call(name) for name in reads],
        decide("approve", 420),
        call("pay_claim", amount=420),
        say("Approved and paid."),
    )
    assert run(llm) == (True, "CLM-1001: approve, $420.00, paid")

    claim = client.get(CLAIM).json()
    assert claim["status"] == "decided"
    assert claim["decision"]["reason"] == REASON
    assert claim["payment"]["amount"] == 420

    steps = client.get(f"{CLAIM}/steps").json()
    names = [*reads, "decide_claim", "pay_claim"]
    assert [s["title"] for s in steps if s["kind"] == "tool_call"] == names
    assert [s["title"] for s in steps if s["kind"] == "tool_result"] == names
    assert steps[-1]["kind"] == "message"
    assert {s["thread_id"] for s in steps} == {"t"}
    results = [s["content"] for s in steps if s["kind"] == "tool_result"]
    assert json.loads(results[1])["policy_id"] == "POL-2001"
    assert json.loads(results[2])["customer_id"] == "CUS-3001"


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_decline_and_refer(client, decision):
    outcome = run(stub(decide(decision, 0), say("Done.")))
    assert outcome == (True, f"CLM-1001: {decision}")
    claim = client.get(CLAIM).json()
    assert claim["decision"]["decision"] == decision
    assert claim["payment"] is None


def test_the_agent_cannot_pay_over_the_limit(client):
    outcome = run(pays(2000))
    assert outcome.line == "CLM-1001: approve, $2,000.00, waiting for sign-off"
    claim = client.get(CLAIM).json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["payment"] is None
    refusal = client.get(f"{CLAIM}/steps").json()[-2]["content"]
    assert refusal.startswith("Refused:")
    assert "sign-off" in refusal


def test_each_section_read_is_a_reading_step(client):
    run(
        stub(
            call("read_section", document="claims_manual", section=9),
            call("read_section", document="claims_manual", section=99),
            decide("refer", 0),
            say("Referred."),
        )
    )
    steps = client.get(f"{CLAIM}/steps").json()
    (reading,) = [s for s in steps if s["kind"] == "reading"]
    assert reading["title"] == "Claims manual, section 9: Repeat claims"
    assert "third claim within any 12 month period" in reading["content"]
    assert "Meals without receipts" not in reading["content"]
    assert "Refused:" in steps[3]["content"]


def test_steps_are_saved_while_the_agent_works(client):
    seen = []

    def replies():
        yield call("read_claim")
        seen.extend(client.get(f"{CLAIM}/steps").json())
        yield decide("decline", 0)
        yield say("Done.")

    run(StubModel(messages=replies()))
    assert [step["kind"] for step in seen] == ["tool_call", "tool_result"]


def test_a_reply_without_a_decision_fails_the_claim(client):
    decided, line = run(stub(say("Not sure.")))
    assert not decided
    assert line.startswith("CLM-1001: failed, back in the queue.")
    assert client.get(CLAIM).json()["status"] == "waiting"
    assert "before it decided" in client.get(f"{CLAIM}/steps").json()[-1]["content"]


def test_a_second_model_error_leaves_the_claim_for_a_handler(client):
    assert "back in the queue. RuntimeError" in run(stub()).line
    assert "left for a handler. RuntimeError" in run(stub()).line
    assert client.get(CLAIM).json()["status"] == "left_for_handler"


def test_a_tool_error_fails_the_claim(client, monkeypatch):
    def offline(client, path, body):
        raise httpx.ReadTimeout("The backend timed out.")

    monkeypatch.setattr(claim_agent, "submit", offline)
    assert "back in the queue. ReadTimeout" in run(pays(420)).line
    assert client.get(CLAIM).json()["status"] == "waiting"


def test_stopping_the_agent_puts_the_claim_back(client):
    def replies():
        raise KeyboardInterrupt
        yield

    with pytest.raises(KeyboardInterrupt):
        run(StubModel(messages=replies()))
    assert client.get(CLAIM).json()["status"] == "waiting"


def test_a_claim_that_cannot_start_is_reported(client):
    client.post(f"{CLAIM}/start")
    decided, line = run(stub())
    assert not decided
    assert "CLM-1001 is in_progress, not waiting" in line


def test_a_model_error_after_approval_still_pays_once(client):
    outcome = run(stub(decide("approve", 420)))
    assert outcome == (True, "CLM-1001: approve, $420.00, paid")
    claim = client.get(CLAIM).json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420
    assert "so it was paid here" in client.get(f"{CLAIM}/steps").json()[-1]["content"]


def test_a_model_error_over_the_limit_pays_nothing(client):
    run(stub(decide("approve", 2000)))
    claim = client.get(CLAIM).json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["payment"] is None


def test_each_claim_starts_clean(client):
    prompts = []

    class Recorder(StubModel):
        def _generate(self, messages, *args, **kwargs):
            prompts.append(messages)
            return super()._generate(messages, *args, **kwargs)

    llm = Recorder(
        messages=iter([decide("decline", 0), say("."), decide("refer", 0), say(".")])
    )
    run(llm, "CLM-1001", "one")
    run(llm, "CLM-1002", "two")
    assert len(prompts[2]) == 2
    assert prompts[2][1].text == "Work claim CLM-1002."
    assert not any(isinstance(message, AIMessage) for message in prompts[2])
    (thread,) = {
        s["thread_id"] for s in client.get("/api/claims/CLM-1002/steps").json()
    }
    assert thread == "two"


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert model.model().model_name == "deepseek/deepseek-v4.1-flash"
    assert model.model().reasoning_effort == "low"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert model.model().model_name == "openrouter/free"
