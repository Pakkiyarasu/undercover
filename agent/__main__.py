"""Work claims from the command line: uv run -m agent [CLAIM_ID]."""

import sys
from uuid import uuid4

from agent import claim_agent
from agent.api import backend, get


def work(claim_id: str) -> bool:
    """Work one claim, print how it went and return whether it was decided."""
    outcome = claim_agent.run(claim_id, f"{claim_id}-{uuid4()}")
    print(outcome.line, flush=True)
    return outcome.decided


def cli(arguments: list[str]) -> int:
    """Work the claims named, or every waiting claim in queue order."""
    if not arguments:
        with backend() as client:
            claims = get(client, "/api/claims")
        arguments = [c["claim_id"] for c in claims if c["status"] == "waiting"]
    worked = [work(claim_id) for claim_id in arguments]
    print(f"{sum(worked)} of {len(worked)} claims worked")
    return 0 if all(worked) else 1


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
