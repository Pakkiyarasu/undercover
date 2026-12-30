"""A stand-in for the model, which gives scripted replies."""

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

REASON = "The delay is covered."


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


def stub(*replies):
    return StubModel(messages=iter(replies))


def say(text):
    return AIMessage(content=text)


def call(name, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": name}])


def decide(decision, payout):
    return call(
        "decide_claim",
        decision=decision,
        payout=payout,
        reason=REASON,
        policy_section=3,
    )


def pays(amount):
    """A claim agent that approves its claim and pays it."""
    return stub(decide("approve", amount), call("pay_claim", amount=amount), say("."))
