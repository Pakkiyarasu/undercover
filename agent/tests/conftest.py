import pytest
from fastapi.testclient import TestClient

from agent import claim_agent
from backend.main import app
from backend.store import seed


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))
    seed()
    monkeypatch.setattr(claim_agent, "backend", lambda: TestClient(app))
    return TestClient(app)
