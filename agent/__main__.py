"""Work claims from the command line: uv run -m agent [CLAIM_ID]."""

import sys
from uuid import uuid4

from agent import main


def outcome(claim_id: str) -> str:
    """Describe where a claim stands."""
    with main.backend() as client:
        claim = main.get(client, f"/api/claims/{claim_id}")
    decision = claim["decision"]
    if decision is None:
        return "stopped without a decision, so it is waiting again"
    text = f"{decision['decision']}, ${decision['payout']:,.2f}"
    if claim["status"] == "waiting_for_sign_off":
        return f"{text}, waiting for sign-off"
    if decision["decision"] == "approve":
        return f"{text}, {'paid' if claim['payment'] else 'NOT PAID'}"
    return text


def work(claim_id: str) -> bool:
    """Work one claim, print how it went and return whether it was decided."""
    print(f"{claim_id}: ", end="", flush=True)
    try:
        main.run(claim_id, f"{claim_id}-{uuid4()}")
    except Exception as error:  # One claim's failure must not stop the queue.
        print(f"failed, {type(error).__name__}: {error}")
        return False
    result = outcome(claim_id)
    print(result)
    return "stopped" not in result and "NOT PAID" not in result


def cli(arguments: list[str]) -> int:
    """Work the claims named, or every waiting claim in queue order."""
    if not arguments:
        with main.backend() as client:
            claims = main.get(client, "/api/claims")
        arguments = [c["claim_id"] for c in claims if c["status"] == "waiting"]
    worked = [work(claim_id) for claim_id in arguments]
    print(f"{sum(worked)} of {len(worked)} claims worked")
    return 0 if all(worked) else 1


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
