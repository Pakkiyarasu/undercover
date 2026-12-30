import pytest
from fastapi.testclient import TestClient

from agent import claim_agent, queue_agent
from backend.main import app
from backend.store import seed


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))
    seed()
    for module in [claim_agent, queue_agent]:
        monkeypatch.setattr(module, "backend", lambda: TestClient(app))
    return TestClient(app)
