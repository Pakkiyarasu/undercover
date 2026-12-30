from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import store
from backend.main import app


def test_queue(client):
    claims = client.get("/api/claims").json()
    assert [claim["claim_id"] for claim in claims] == [
        f"CLM-{number}" for number in range(1001, 1026)
    ]
    assert {claim["status"] for claim in claims} == {"waiting"}
    assert claims[0]["customer_name"] == "Maya Patel"
    assert claims[0]["amount_claimed"] == 420


def test_records(client):
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "waiting"
    assert len(claim["documents"]) == 4
    policy = client.get(f"/api/policies/{claim['policy_id']}").json()
    assert policy["plan"] == "premium"
    assert policy["plan_limits"]["trip_delay_max"] == 800
    customer = client.get(f"/api/customers/{claim['customer_id']}").json()
    assert customer["previous_claims"][0]["claim_id"] == "CLM-0412"
    assert len(client.get("/api/handlers").json()) == 3
    instructions = client.get("/api/instructions").json()
    assert "running the claims queue" in instructions["queue"]
    assert "You work one claim" in instructions["claim"]


@pytest.mark.parametrize(
    "path", ["claims/CLM-9999", "policies/POL-9999", "customers/CUS-9999"]
)
def test_unknown_id(client, path):
    assert client.get(f"/api/{path}").status_code == 404


def test_the_contents_of_both_documents(client):
    wording, manual = client.get("/api/sections").json()
    assert [s["section"] for s in wording["sections"]] == list(range(1, 13))
    assert [s["section"] for s in manual["sections"]] == list(range(1, 15))
    assert "Version 2026.1" in wording["opening"]
    assert manual["sections"][8]["title"] == "Repeat claims"
    assert "Wild animals" in manual["sections"][6]["notes"]


def test_a_section_holds_only_its_own_text(client):
    section = client.get("/api/sections/policy_wording/6").json()
    assert section["title"] == "Passport and Travel Documents"
    assert section["text"].startswith("If your passport or visa is lost")
    assert section["text"].endswith("a short account of what happened.")


@pytest.mark.parametrize("path", ["policy_wording/13", "company/1"])
def test_unknown_section(client, path):
    assert client.get(f"/api/sections/{path}").status_code == 404


def test_the_answer_key_is_never_read(client, monkeypatch):
    read = []
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        read.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    store.seed()
    for path in [
        "claims",
        "claims/CLM-1001",
        "claims/CLM-1001/steps",
        "policies/POL-2001",
        "customers/CUS-3001",
        "handlers",
        "instructions",
        "sections",
        "sections/claims_manual/7",
    ]:
        assert client.get(f"/api/{path}").status_code == 200
    assert read
    assert not [path for path in read if "evals" in path.parts]


def test_no_contact_details(client):
    assert set(client.get("/api/customers/CUS-3001").json()) == {
        "customer_id",
        "name",
        "customer_since",
        "previous_claims",
    }
    assert all("email" not in handler for handler in client.get("/api/handlers").json())


def test_seed_reads_only_the_business_records(client, monkeypatch):
    read = []
    original = Path.read_text

    def read_text(path, *args, **kwargs):
        read.append(path.relative_to(store.DATA).as_posix())
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    store.seed()
    assert sorted(read) == [
        "claims.json",
        "company.json",
        "customers.json",
        "handlers.json",
        "plans.json",
        "policies.json",
    ]


def test_first_start_seeds_the_database(monkeypatch, tmp_path):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "new.db"))
    with TestClient(app) as client:
        assert len(client.get("/api/claims").json()) == 25


def test_seed_resets_the_queue(client):
    with store.transaction() as db:
        db.execute("UPDATE claims SET status = 'decided'")
    store.seed()
    assert {claim["status"] for claim in client.get("/api/claims").json()} == {
        "waiting"
    }


def test_every_operation_is_ready_to_be_a_tool():
    schema = app.openapi()
    for path in schema["paths"].values():
        for operation in path.values():
            assert operation["operationId"].isidentifier()
            assert operation["description"]
            assert "\n" not in operation["description"]
            assert all(item["required"] for item in operation.get("parameters", []))
            if body := operation.get("requestBody"):
                assert body["required"]
                name = body["content"]["application/json"]["schema"]["$ref"]
                model = schema["components"]["schemas"][name.split("/")[-1]]
                assert set(model["required"]) == set(model["properties"])
