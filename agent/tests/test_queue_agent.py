import threading

import pytest
from langchain_core.messages import AIMessage

from agent import claim_agent, queue_agent
from agent.tests.stubs import StubModel, call, decide, pays, say, stub

FIRST_FIVE = [f"CLM-{number}" for number in range(1001, 1006)]


def item(claim_id, status):
    return {"content": f"Work {claim_id}", "claim_id": claim_id, "status": status}


def work(claim_id):
    return call("work_claim", claim_id=claim_id)


def status(client, claim_id):
    return client.get(f"/api/claims/{claim_id}").json()["status"]


def latest(client):
    return client.get("/api/runs/latest").json()


@pytest.fixture
def claims(monkeypatch):
    """Give each claim agent the next model in a list, or one that pays $50."""
    models = []
    monkeypatch.setattr(
        claim_agent, "model", lambda: models.pop(0) if models else pays(50)
    )
    return models


class Recorder(StubModel):
    """A stub that keeps what the queue agent was sent."""

    def _generate(self, messages, *args, **kwargs):
        prompts.append([message.text for message in messages])
        return super()._generate(messages, *args, **kwargs)


prompts: list[list[str]] = []


@pytest.fixture(autouse=True)
def no_prompts():
    prompts.clear()


def test_a_capped_run_works_five_and_leaves_the_rest(client, claims, capsys):
    done = [item(claim_id, "done") for claim_id in FIRST_FIVE]
    llm = stub(
        call("list_claims"),
        call("write_todos", todos=[item(c, "to_do") for c in FIRST_FIVE]),
        *[work(claim_id) for claim_id in FIRST_FIVE],
        work("CLM-1006"),
        call("write_todos", todos=done),
        say("Five approved."),
    )
    assert queue_agent.run_queue(5, llm)
    statuses = [claim["status"] for claim in client.get("/api/claims").json()]
    assert statuses == ["decided"] * 5 + ["waiting"] * 20
    run = latest(client)
    assert (run["status"], run["summary"]) == ("finished", "Five approved.")
    assert run["todos"] == done
    assert "CLM-1005: approve, $50.00, paid" in capsys.readouterr().out


def test_the_agent_is_told_the_cap_and_its_refusal(client, claims):
    llm = Recorder(
        messages=iter([work("CLM-1003"), work("CLM-1004"), say("One approved.")])
    )
    queue_agent.run_queue(1, llm)
    assert "capped at 1 claims" in prompts[0][1]
    assert prompts[-1][-1] == "Refused: this run is capped at 1 claims"


def test_a_failed_claim_is_tried_again_and_does_not_stop_the_run(client, claims):
    claims += [stub(), pays(50), pays(60)]
    llm = stub(work("CLM-1001"), work("CLM-1002"), work("CLM-1001"), say("Done."))
    assert queue_agent.run_queue(2, llm)
    claim = client.get("/api/claims/CLM-1001").json()
    assert (claim["status"], claim["attempts"]) == ("decided", 2)
    assert claim["payment"]["amount"] == 60
    assert status(client, "CLM-1002") == "decided"


def test_a_claim_that_fails_twice_is_left_for_a_handler(client, claims):
    claims += [stub(), stub()]
    left = item("CLM-1001", "left_for_handler")
    llm = stub(
        work("CLM-1001"),
        work("CLM-1001"),
        work("CLM-1001"),
        call("write_todos", todos=[left]),
        say("One left."),
    )
    assert queue_agent.run_queue(1, llm)
    assert client.get("/api/claims/CLM-1001").json()["attempts"] == 2
    assert status(client, "CLM-1001") == "left_for_handler"
    assert latest(client)["todos"] == [left]


def test_missed_claims_and_open_items_send_the_agent_back(client, claims):
    claims += [stub()]
    llm = Recorder(
        messages=iter(
            [
                call("write_todos", todos=[item("CLM-1001", "to_do")]),
                work("CLM-1001"),
                say("Finished."),
                work("CLM-1001"),
                work("CLM-1002"),
                call("write_todos", todos=[item("CLM-1001", "done")]),
                say("Two approved."),
            ]
        )
    )
    assert queue_agent.run_queue(2, llm)
    reminder = prompts[3][-1]
    assert "Claims still to work: CLM-1001, CLM-1002." in reminder
    assert "Items still open on your list: Work CLM-1001." in reminder
    assert latest(client)["summary"] == "Two approved."


def test_an_agent_that_ignores_two_reminders_is_let_go(client, claims, capsys):
    assert not queue_agent.run_queue(2, stub(say("a"), say("b"), say("c")))
    assert "Not worked: CLM-1001, CLM-1002" in capsys.readouterr().out
    assert latest(client)["summary"] == "c"


def test_claims_asked_for_together_are_worked_one_by_one(client, claims):
    working = threading.Semaphore(1)
    together = []

    def replies():
        together.append(not working.acquire(blocking=False))
        yield decide("decline", 0)
        working.release()
        yield say("Declined.")

    claims += [StubModel(messages=replies()) for _ in range(4)]
    calls = [
        {"name": "work_claim", "args": {"claim_id": c}, "id": c} for c in FIRST_FIVE[:4]
    ]
    llm = stub(AIMessage(content="", tool_calls=calls), say("Four declined."))
    assert queue_agent.run_queue(4, llm)
    assert together == [False] * 4


def test_the_queue_agent_sees_only_the_report(client, claims):
    claims += [stub(decide("decline", 0), say("A long private thought."))]
    llm = Recorder(messages=iter([work("CLM-1001"), say("One declined.")]))
    queue_agent.run_queue(1, llm)
    assert prompts[-1][-1] == "CLM-1001: decline"
    assert "private thought" not in str(prompts)


def test_a_list_that_contradicts_the_records_is_refused(client, claims):
    llm = Recorder(
        messages=iter(
            [
                call("write_todos", todos=[item("CLM-1001", "done")]),
                work("CLM-1001"),
                say("."),
            ]
        )
    )
    queue_agent.run_queue(1, llm)
    assert prompts[1][-1].startswith("Refused:")
    assert latest(client)["todos"] == []


def test_a_model_error_stops_the_run_and_leaves_the_rest_waiting(
    client, claims, capsys
):
    assert not queue_agent.run_queue(3, stub(work("CLM-1001")))
    run = latest(client)
    assert run["status"] == "stopped"
    assert "RuntimeError" in run["summary"]
    assert status(client, "CLM-1001") == "decided"
    assert "Not worked: CLM-1002, CLM-1003" in capsys.readouterr().out


def test_ctrl_c_marks_the_run_stopped(client, claims):
    def replies():
        raise KeyboardInterrupt
        yield

    with pytest.raises(KeyboardInterrupt):
        queue_agent.run_queue(3, StubModel(messages=replies()))
    assert latest(client)["status"] == "stopped"
