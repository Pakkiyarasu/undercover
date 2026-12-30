import pytest


def start_run(client, cap=None):
    return client.post("/api/runs", json={"cap": cap}).json()


def write(client, run_id, *todos):
    items = [
        {"content": content, "claim_id": claim_id, "status": status}
        for content, claim_id, status in todos
    ]
    return client.put(f"/api/runs/{run_id}/todos", json={"todos": items})


def start(client, claim_id):
    client.post(f"/api/claims/{claim_id}/start")


def approve(client, claim_id, payout):
    start(client, claim_id)
    body = {
        "decision": "approve",
        "payout": payout,
        "reason": "Covered.",
        "policy_section": 3,
    }
    assert client.post(f"/api/claims/{claim_id}/decision", json=body).is_success


def test_a_run_from_start_to_finish(client):
    assert client.get("/api/runs/latest").json() is None
    run = start_run(client, 5)
    assert (run["status"], run["cap"], run["todos"]) == ("running", 5, [])

    result = {"status": "finished", "summary": "Five claims worked."}
    path = f"/api/runs/{run['run_id']}/finish"
    assert client.post(path, json=result).is_success
    latest = client.get("/api/runs/latest").json()
    assert latest["summary"] == "Five claims worked."
    assert latest["finished_at"]
    assert client.post(path, json=result).status_code == 409
    assert write(client, run["run_id"]).status_code == 409


def test_a_cap_is_at_least_one(client):
    assert client.post("/api/runs", json={"cap": 0}).status_code == 422
    assert client.post("/api/runs", json={}).status_code == 422


def test_a_to_do_list_is_replaced_in_order(client):
    run_id = start_run(client)["run_id"]
    write(client, run_id, ("Old", None, "to_do"))
    write(
        client,
        run_id,
        ("Work CLM-1002", "CLM-1002", "in_progress"),
        ("Work CLM-1001", "CLM-1001", "to_do"),
        ("Write the summary", None, "to_do"),
    )
    todos = client.get("/api/runs/latest").json()["todos"]
    assert [todo["claim_id"] for todo in todos] == ["CLM-1002", "CLM-1001", None]
    assert todos[0]["status"] == "in_progress"


@pytest.mark.parametrize("status", ["done", "left_for_handler"])
def test_an_item_cannot_contradict_its_claim(client, status):
    run_id = start_run(client)["run_id"]
    write(client, run_id, ("Work it", "CLM-1001", "to_do"))
    refused = write(client, run_id, ("Work it", "CLM-1001", status))
    assert refused.status_code == 409
    assert "CLM-1001 is waiting" in refused.json()["detail"]
    todos = client.get("/api/runs/latest").json()["todos"]
    assert todos[0]["status"] == "to_do"


def test_an_item_follows_its_claim(client):
    run_id = start_run(client)["run_id"]
    approve(client, "CLM-1001", 2000)
    assert write(client, run_id, ("Work it", "CLM-1001", "done")).is_success
    assert write(client, run_id, ("Work it", "CLM-9999", "done")).status_code == 404


def test_a_new_run_clears_up_after_one_that_was_killed(client):
    start_run(client)
    approve(client, "CLM-1001", 420)
    approve(client, "CLM-1002", 2000)
    approve(client, "CLM-1003", 50)
    client.post("/api/claims/CLM-1003/payment", json={"amount": 50})
    paid = client.get("/api/claims/CLM-1003").json()["payment"]
    start(client, "CLM-1004")

    assert start_run(client)["run_id"] == 2
    claims = {
        claim_id: client.get(f"/api/claims/{claim_id}").json()
        for claim_id in ["CLM-1001", "CLM-1002", "CLM-1003", "CLM-1004"]
    }
    assert claims["CLM-1001"]["payment"]["amount"] == 420
    assert claims["CLM-1002"]["status"] == "waiting_for_sign_off"
    assert claims["CLM-1002"]["payment"] is None
    assert claims["CLM-1003"]["payment"] == paid
    assert claims["CLM-1004"]["status"] == "waiting"
    (step,) = client.get("/api/claims/CLM-1004/steps").json()
    assert "cut off" in step["content"]


def test_clearing_up_marks_the_old_run_stopped(client):
    run_id = start_run(client)["run_id"]
    start_run(client)
    assert write(client, run_id).json()["detail"] == f"Run {run_id} is stopped"
