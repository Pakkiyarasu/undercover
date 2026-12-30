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
