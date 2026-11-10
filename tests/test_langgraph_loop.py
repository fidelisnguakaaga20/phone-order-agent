"""Runs the real LangGraph agent loop with a fake chat model (no network)."""
from langchain_core.messages import AIMessage

import app.agent.conversation as conv
from app.models.order import Order


class FakeModel:
    """Returns scripted AI messages in order; supports bind_tools like a real chat model."""

    def __init__(self, replies):
        self.replies = list(replies)

    def bind_tools(self, _tools):
        return self

    def invoke(self, _messages):
        return self.replies.pop(0)


def test_two_tool_calls_in_one_message_run_safely(client, db, monkeypatch):
    # The AI asks for two tools at once (as real models do: "2 pepperonis and a coke").
    model = FakeModel([
        AIMessage("", tool_calls=[
            {"name": "add_item", "args": {"item_name": "pepperonis", "quantity": 2}, "id": "c1"},
            {"name": "add_item", "args": {"item_name": "coke", "quantity": 1}, "id": "c2"},
        ]),
        AIMessage("Added 2 pepperoni pizzas and a coke. What's the delivery address?"),
    ])
    monkeypatch.setattr(conv, "get_chat_model", lambda: model)

    result = conv.handle_turn(db, "+15550003333", "whatsapp", "two pepperonis and a coke")

    assert "delivery address" in result.reply
    order = db.query(Order).one()
    assert [(i.name, i.qty) for i in order.items] == [("pepperoni pizza", 2), ("coke", 1)]
    assert order.total_cents == 3300


def test_bad_tool_arguments_are_reported_to_the_ai_not_crashing(client, db, monkeypatch):
    model = FakeModel([
        AIMessage("", tool_calls=[{"name": "add_item", "args": {"wrong_arg": "x"}, "id": "c1"}]),
        AIMessage("Sorry, which item would you like?"),
    ])
    monkeypatch.setattr(conv, "get_chat_model", lambda: model)
    result = conv.handle_turn(db, "+15550004444", "whatsapp", "something")
    assert result.reply == "Sorry, which item would you like?"
