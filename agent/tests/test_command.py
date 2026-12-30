import httpx
import pytest

from agent import __main__ as command
from agent import claim_agent, queue_agent
from agent.tests.stubs import call, pays, say, stub


def test_one_claim(client, monkeypatch, capsys):
    monkeypatch.setattr(claim_agent, "model", lambda: pays(420))
    assert command.cli(["CLM-1001"]) == 0
    assert "CLM-1001: approve, $420.00, paid" in capsys.readouterr().out
    assert client.get("/api/runs/latest").json() is None


def test_one_claim_that_fails(client, monkeypatch, capsys):
    monkeypatch.setattr(claim_agent, "model", stub)
    assert command.cli(["CLM-1001"]) == 1
    assert "back in the queue" in capsys.readouterr().out


def test_a_capped_run(client, monkeypatch, capsys):
    monkeypatch.setattr(claim_agent, "model", lambda: pays(420))
    llm = stub(call("work_claim", claim_id="CLM-1001"), say("One approved."))
    monkeypatch.setattr(queue_agent, "model", lambda: llm)
    assert command.cli(["--cap", "1"]) == 0
    assert "One approved." in capsys.readouterr().out


def test_a_run_that_stops_early(client, monkeypatch):
    monkeypatch.setattr(queue_agent, "model", stub)
    assert command.cli([]) == 1


def test_the_backend_is_down(monkeypatch, capsys):
    def offline(cap):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(queue_agent, "run_queue", offline)
    assert command.cli([]) == 1
    assert "The run failed. ConnectError" in capsys.readouterr().out


def test_ctrl_c(monkeypatch, capsys):
    def interrupted(cap):
        raise KeyboardInterrupt

    monkeypatch.setattr(queue_agent, "run_queue", interrupted)
    assert command.cli([]) == 130
    assert "Stopped." in capsys.readouterr().out


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--cap", "0"], "whole number from 1 up"),
        (["CLM-1001", "--cap", "5"], "not allowed with"),
    ],
)
def test_arguments_that_are_refused(capsys, arguments, message):
    with pytest.raises(SystemExit):
        command.cli(arguments)
    assert message in capsys.readouterr().err
