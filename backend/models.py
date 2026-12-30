"""What the backend accepts."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, model_validator

Money = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Text = Annotated[str, Field(min_length=1)]


class Step(BaseModel):
    """One step of the agent's work."""

    thread_id: Text
    kind: Literal["message", "tool_call", "tool_result", "reading", "stopped"]
    title: Text
    content: str


class Decision(BaseModel):
    """The decision on a claim."""

    decision: Literal["approve", "decline", "refer"]
    payout: Money
    reason: Text
    policy_section: Annotated[int, Field(ge=1, le=12)]

    @model_validator(mode="after")
    def payout_matches_decision(self) -> Self:
        """Only an approval has a payout."""
        if (self.decision == "approve") != (round(self.payout * 100) > 0):
            raise ValueError("approve needs a payout above 0; decline and refer need 0")
        return self


class Payment(BaseModel):
    """A payment on a claim."""

    amount: Money


class SignOff(BaseModel):
    """A handler's sign-off."""

    handler_id: Text


class Failure(BaseModel):
    """Why an attempt on a claim failed."""

    thread_id: Text
    reason: Text


class NewRun(BaseModel):
    """A run on the queue, capped at a number of claims or null for no cap."""

    cap: Annotated[int, Field(ge=1)] | None


class Todo(BaseModel):
    """One item on a run's to-do list, about a claim or null for anything else."""

    content: Text
    claim_id: str | None
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


class Todos(BaseModel):
    """A run's whole to-do list, in order."""

    todos: list[Todo]


class RunResult(BaseModel):
    """How a run ended."""

    status: Literal["finished", "stopped"]
    summary: Text
