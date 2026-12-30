import pytest

CLAIM = "/api/claims/CLM-1001"


def decide(client, decision="approve", payout=420.0, **changes):
    body = {
        "decision": decision,
        "payout": payout,
        "reason": "The delay is covered.",
        "policy_section": 3,
    }
    return client.post(f"{CLAIM}/decision", json=body | changes)


def pay(client, amount):
    return client.post(f"{CLAIM}/payment", json={"amount": amount})


def sign_off(client, handler_id="HND-01"):
    return client.post(f"{CLAIM}/sign-off", json={"handler_id": handler_id})


@pytest.fixture
def started(client):
    assert client.post(f"{CLAIM}/start").json()["status"] == "in_progress"
    return client


def fail(client):
    body = {"thread_id": "t", "reason": "The model timed out."}
    return client.post(f"{CLAIM}/failure", json=body)


def test_a_claim_gets_two_attempts(started):
    assert started.post(f"{CLAIM}/start").status_code == 409
    assert fail(started).json()["status"] == "waiting"
    assert fail(started).status_code == 409

    assert started.post(f"{CLAIM}/start").json()["attempts"] == 2
    assert fail(started).json()["status"] == "left_for_handler"
    assert started.post(f"{CLAIM}/start").status_code == 409

    first, second = started.get(f"{CLAIM}/steps").json()
    assert first["title"] == "Attempt 1 failed"
    assert first["content"] == "The model timed out.\nThe claim is back in the queue."
    assert second["content"].endswith("The claim is left for a handler.")


def test_a_decided_claim_cannot_be_failed(started):
    decide(started)
    assert fail(started).status_code == 409
    assert started.get(CLAIM).json()["status"] == "decided"


def test_a_waiting_claim_cannot_be_decided(client):
    assert decide(client).status_code == 409


def test_approve_and_pay_once(started):
    claim = decide(started).json()
    assert claim["status"] == "decided"
    assert claim["decision"]["payout"] == 420
    assert claim["payment"] is None
    assert pay(started, 419.99).status_code == 409
    assert pay(started, 420).json()["payment"]["amount"] == 420
    assert pay(started, 420).status_code == 409
    assert decide(started).status_code == 409


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_only_an_approved_claim_is_paid(started, decision):
    assert pay(started, 420).status_code == 409
    assert decide(started, decision, 0).json()["status"] == "decided"
    assert pay(started, 0).status_code == 409
    assert pay(started, 420).status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"payout": 0},
        {"payout": 0.001},
        {"decision": "decline"},
        {"decision": "refer"},
        {"decision": "maybe"},
        {"payout": -1},
        {"reason": ""},
        {"policy_section": 13},
    ],
)
def test_incomplete_decisions_are_refused(started, body):
    assert decide(started, **body).status_code == 422
    assert started.get(CLAIM).json()["status"] == "in_progress"


def test_the_limit_itself_needs_no_sign_off(started):
    assert decide(started, payout=1000.00).json()["status"] == "decided"
    assert pay(started, 1000.00).status_code == 200


def test_over_the_limit_waits_for_sign_off(started):
    assert decide(started, payout=1000.01).json()["status"] == "waiting_for_sign_off"
    blocked = pay(started, 1000.01)
    assert blocked.status_code == 409
    assert "sign-off" in blocked.json()["detail"]
    assert started.get(CLAIM).json()["payment"] is None

    claim = sign_off(started).json()
    assert claim["status"] == "decided"
    assert claim["sign_off"]["name"] == "Dana Whitfield"
    assert claim["payment"]["amount"] == 1000.01
    assert pay(started, 1000.01).status_code == 409
    assert sign_off(started).status_code == 409


def test_sign_off_is_refused(started):
    assert sign_off(started).status_code == 409
    decide(started, payout=2000)
    assert sign_off(started, "HND-99").status_code == 404
    assert started.get(CLAIM).json()["status"] == "waiting_for_sign_off"


def test_steps(client):
    step = {
        "thread_id": "thread-1",
        "kind": "tool_call",
        "title": "read_claim",
        "content": "{}",
    }
    assert client.post(f"{CLAIM}/steps", json=step).status_code == 200
    (saved,) = client.get(f"{CLAIM}/steps").json()
    assert saved.items() >= step.items()
    assert client.get("/api/claims/CLM-9999/steps").status_code == 404
