from agent import __main__ as command
from agent import claim_agent
from agent.tests.stubs import pays, stub


def test_one_claim(client, monkeypatch, capsys):
    monkeypatch.setattr(claim_agent, "model", lambda: pays(420))
    assert command.cli(["CLM-1001"]) == 0
    assert "CLM-1001: approve, $420.00, paid" in capsys.readouterr().out


def test_one_claim_that_fails(client, monkeypatch, capsys):
    monkeypatch.setattr(claim_agent, "model", stub)
    assert command.cli(["CLM-1001"]) == 1
    assert "back in the queue" in capsys.readouterr().out
