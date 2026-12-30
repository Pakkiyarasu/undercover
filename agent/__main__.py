"""Work claims from the command line: uv run -m agent [CLAIM_ID | --cap N]."""

import argparse
import sys
from uuid import uuid4

from agent import claim_agent, queue_agent
from agent.api import describe


def positive(text: str) -> int:
    """Read a cap, which is at least 1."""
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError("the cap must be a whole number from 1 up")
    return int(text)


def work(claim_id: str) -> bool:
    """Work one named claim, and return whether it was decided."""
    decided, line = claim_agent.run(claim_id, f"{claim_id}-{uuid4()}")
    print(line)
    return decided


def cli(arguments: list[str]) -> int:
    """Work one named claim, or run the queue."""
    parser = argparse.ArgumentParser(
        prog="uv run -m agent", description="Run the claims queue, or work one claim."
    )
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("claim_id", nargs="?", help="work this one claim")
    choice.add_argument(
        "--cap", type=positive, help="work at most this many claims from the queue"
    )
    options = parser.parse_args(arguments)
    try:
        if options.claim_id:
            done = work(options.claim_id)
        else:
            done = queue_agent.run_queue(options.cap)
        return 0 if done else 1
    except KeyboardInterrupt:
        print("Stopped.")
        return 130
    except Exception as error:  # The backend isn't answering.
        print(f"The run failed. {describe(error)}")
        return 1


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
