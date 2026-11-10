"""
Conversation engine shared by voice and WhatsApp.

handle_turn(db, phone, channel, text) runs one customer message:
  1. Lock this phone number's session row (same customer: one message at a time;
     different customers: fully parallel and isolated).
  2. If an order summary is waiting for YES/NO, handle that deterministically
     (no AI involved): YES confirms + emails the restaurant, NO cancels.
  3. Otherwise run the LangGraph agent (LLM <-> tools loop) to continue the conversation.
  4. Save the chat history and commit.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from langchain_core.messages import (
    AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage, messages_from_dict, messages_to_dict,
)
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import tools_condition
from sqlalchemy.orm import Session

from app.agent.llm import get_chat_models
from app.agent.prompt import build_system_prompt
from app.agent.tools import OrderContext, build_tools, order_summary
from app.core.config import settings
from app.models.conversation import ConversationSession
from app.models.order import Order, OrderStatus
from app.services.menu_service import load_menu
from app.services.order_service import (
    cancel_order, confirm_order, get_or_create_customer, normalize_phone, send_confirmation_email,
)

log = logging.getLogger("agent")

ORDERING = "ORDERING"
AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
ASK_SAVE_ADDRESS = "ASK_SAVE_ADDRESS"
DONE = "DONE"

MAX_HUMAN_TURNS_KEPT = 10
FULL_DETAIL_TURNS = 2

YES_FIRST_WORDS = {"yes", "y", "yeah", "yea", "yep", "yup", "ya", "sure", "ok", "okay", "correct", "confirm",
                   "confirmed", "absolutely", "definitely", "perfect"}
NO_FIRST_WORDS = {"no", "n", "nope", "nah", "cancel"}
NO_ONLY_WORDS = NO_FIRST_WORDS | {"thanks", "thank", "you", "please", "it", "the", "my", "order", "that",
                                  "i", "don't", "dont", "want", "do", "not", "anymore", "sorry"}
# Words that mean "yes/no, BUT change something" -> not a plain answer, let the agent handle it
CHANGE_WORDS = {"but", "change", "add", "remove", "instead", "actually", "without", "except", "wrong",
                "different", "update", "edit", "replace", "more", "less", "also", "plus", "make"}


@dataclass
class TurnResult:
    reply: str
    review_sent: bool = False   # summary was just sent for YES/NO (voice: end the call)
    order_id: int | None = None


# --- helpers -----------------------------------------------------------------------------

def _intent(text: str) -> str | None:
    """
    Plain YES / NO answer? Accepts natural forms ("yes that's correct", "ok confirm", "no thanks"),
    but anything that also asks for a change ("yes but add a coke") returns None.
    """
    words = re.sub(r"[^a-z' ]", " ", (text or "").lower()).split()
    if not words or len(words) > 8 or CHANGE_WORDS.intersection(words):
        return None
    if words[0] in YES_FIRST_WORDS or words[:2] == ["go", "ahead"]:
        return "yes"
    # NO only when the whole message is a refusal ("no", "no thanks", "cancel the order").
    # "no that's everything" / "no, nothing else" mean "nothing to add", not "cancel".
    if (words[0] in NO_FIRST_WORDS or "cancel" in words) and set(words) <= NO_ONLY_WORDS:
        return "no"
    return None


def _lock_session(db: Session, phone: str) -> ConversationSession:
    """Get this phone's session, locking the row until commit (Postgres). Creates it if missing."""
    q = db.query(ConversationSession).filter(ConversationSession.phone_number == phone)
    if db.bind.dialect.name == "postgresql":
        q = q.with_for_update()
    session = q.first()
    if session:
        return session
    session = ConversationSession(phone_number=phone, stage=ORDERING, messages_json="[]")
    db.add(session)
    db.flush()
    return session


def _expired(session: ConversationSession) -> bool:
    if not session.updated_at:
        return False
    updated = session.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - updated > timedelta(minutes=settings.SESSION_TIMEOUT_MINUTES)


def _reset(session: ConversationSession) -> None:
    session.stage = ORDERING
    session.order_id = None
    session.messages_json = "[]"


def _load_messages(session: ConversationSession) -> list[BaseMessage]:
    try:
        return messages_from_dict(json.loads(session.messages_json or "[]"))
    except Exception:  # noqa: BLE001 - corrupted history: start fresh rather than fail the call
        return []


def _save_messages(session: ConversationSession, messages: list[BaseMessage]) -> None:
    """
    Keep the history small (every token is sent to the AI on every step):
    - only the last MAX_HUMAN_TURNS_KEPT customer turns, starting at a customer message;
    - older turns keep just what was said (tool calls/results dropped: the current order
      is already in the system prompt). The last FULL_DETAIL_TURNS turns are kept in full.
    """
    human_idx = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if len(human_idx) > MAX_HUMAN_TURNS_KEPT:
        messages = messages[human_idx[-MAX_HUMAN_TURNS_KEPT]:]
        human_idx = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if len(human_idx) > FULL_DETAIL_TURNS:
        cut = human_idx[-FULL_DETAIL_TURNS]
        older = [m for m in messages[:cut]
                 if isinstance(m, HumanMessage) or (isinstance(m, AIMessage) and not m.tool_calls and m.content)]
        messages = older + messages[cut:]
    session.messages_json = json.dumps(messages_to_dict(messages))


def _clean(text: str) -> str:
    """Remove any leaked reasoning tags and tidy whitespace."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return text.strip()


# --- the LangGraph agent -------------------------------------------------------------------

def run_agent(ctx: OrderContext, history: list[BaseMessage]) -> list[BaseMessage]:
    """
    LLM <-> tools loop built with LangGraph. Returns the new messages produced this turn.
    Tests replace this function with a scripted fake.
    """
    tools = build_tools(ctx)
    by_name = {t.name: t for t in tools}
    bound = [m.bind_tools(tools) for m in get_chat_models()]
    model = bound[0].with_fallbacks(bound[1:]) if len(bound) > 1 else bound[0]
    system = SystemMessage(content=build_system_prompt(ctx))

    def call_model(state: MessagesState):
        messages = [system, *state["messages"]]
        try:
            response = model.invoke(messages)
            usage = getattr(response, "usage_metadata", None) or {}
            log.info("llm_call tokens_in=%s tokens_out=%s", usage.get("input_tokens"), usage.get("output_tokens"))
            return {"messages": [response]}
        except Exception as e:  # noqa: BLE001
            # Some models occasionally invent a tool name (e.g. "set_address"); the provider then
            # rejects the whole reply. Retry once, reminding the model of the exact tool names.
            if "tool" not in str(e).lower():
                raise
            log.warning("model_tool_call_rejected", extra={"err": str(e)[:300]})
            reminder = SystemMessage(
                "Your previous attempt called a tool that does not exist. Use ONLY these exact tool names: "
                + ", ".join(by_name) + "."
            )
            return {"messages": [model.invoke([*messages, reminder])]}

    def run_tools(state: MessagesState):
        # Run tool calls ONE AT A TIME: they share this turn's database session, and running
        # them in parallel (LangGraph's default ToolNode) corrupts the session.
        out = []
        for call in state["messages"][-1].tool_calls:
            log.info("tool_call %s %s", call["name"], call["args"])
            tool = by_name.get(call["name"])
            try:
                result = tool.invoke(call["args"]) if tool else f"Unknown tool '{call['name']}'."
            except Exception as e:  # noqa: BLE001 - report bad arguments back to the AI instead of failing
                log.warning("tool_failed", extra={"tool": call["name"], "err": str(e)})
                result = f"Tool error: {e}"
            out.append(ToolMessage(content=str(result), tool_call_id=call["id"], name=call["name"]))
        return {"messages": out}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", call_model)
    graph.add_node("tools", run_tools)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)
    graph.add_edge("tools", "agent")
    app = graph.compile()

    result = app.invoke({"messages": history}, config={"recursion_limit": 24})
    return result["messages"][len(history):]


# --- one turn ------------------------------------------------------------------------------

def handle_turn(db: Session, phone: str, channel: str, text: str) -> TurnResult:
    phone = normalize_phone(phone)
    customer = get_or_create_customer(db, phone)
    session = _lock_session(db, phone)
    if _expired(session) or session.stage == DONE:
        _reset(session)
    session.last_channel = channel

    text = (text or "").strip()
    intent = _intent(text)

    # 1) YES / NO on an order summary: deterministic confirmation gate (no AI)
    if session.stage == AWAITING_CONFIRMATION and intent:
        order = db.get(Order, session.order_id) if session.order_id else None
        if not order or order.status != OrderStatus.DRAFT:
            _reset(session)
            db.commit()
            return TurnResult("I couldn't find a pending order. Would you like to start a new one?")
        if intent == "yes":
            confirm_order(db, order)
            send_confirmation_email(db, order)
            thanks = f"Thank you, {customer.name}!" if customer.name else "Thank you!"
            if order.address and order.address != customer.default_address:
                session.stage = ASK_SAVE_ADDRESS
                reply = (f"Confirmed! Order #{order.id} has been placed and the restaurant has it. {thanks}\n\n"
                         f"Can I save \"{order.address}\" as your address for future orders? Reply YES or NO.")
            else:
                session.stage = DONE
                reply = f"Confirmed! Order #{order.id} has been placed. {thanks} Enjoy your meal."
        else:
            cancel_order(db, order)
            session.stage = DONE
            reply = "Your order has been cancelled. No order was placed. Message us anytime to start a new one."
        _save_messages(session, _load_messages(session) + [HumanMessage(text), AIMessage(reply)])
        db.commit()
        return TurnResult(reply, order_id=order.id)

    # 2) Save-address question after confirmation
    if session.stage == ASK_SAVE_ADDRESS and intent:
        order = db.get(Order, session.order_id) if session.order_id else None
        if intent == "yes" and order and order.address:
            customer.default_address = order.address
            db.add(customer)
            reply = "Saved! Next time I'll offer to deliver there. Thanks for ordering with us!"
        else:
            reply = "No problem, I won't save it. Thanks for ordering with us!"
        session.stage = DONE
        db.commit()
        return TurnResult(reply)
    if session.stage == ASK_SAVE_ADDRESS:   # they moved on: start a new conversation
        _reset(session)

    # 3) Anything else goes to the AI agent. A change to the order re-opens it (a new summary is needed);
    #    just chatting while a summary is pending keeps it waiting for YES/NO.
    was_awaiting = session.stage == AWAITING_CONFIRMATION
    ctx = OrderContext(db=db, customer=customer, session=session, menu=load_menu(), channel=channel,
                       awaiting_confirmation=was_awaiting)
    history = _load_messages(session) + [HumanMessage(text or "(the customer is on the line)")]
    try:
        new_messages = run_agent(ctx, history)
    except Exception:  # noqa: BLE001 - never leave the customer without an answer
        log.exception("agent_failed")
        db.rollback()
        return TurnResult("Sorry, I had a problem just now. Could you say that again?")

    reply = next((_clean(m.content) for m in reversed(new_messages)
                  if isinstance(m, AIMessage) and isinstance(m.content, str) and _clean(m.content)), "")

    order = ctx.order(create=False)
    if ctx.review_sent and order:
        session.stage = AWAITING_CONFIRMATION
        if channel == "whatsapp":
            # The summary always comes from the database, never from the AI's wording.
            reply = build_summary_message(customer.name, order)
    elif was_awaiting and not ctx.modified and order:
        session.stage = AWAITING_CONFIRMATION
        # Whatever the AI said, the customer must know the order is not placed yet.
        reply = (f"{reply}\n\n" if reply else "") + (
            "Your order is not placed yet. Reply YES to confirm it or NO to cancel."
            if channel == "whatsapp" else "Your order isn't placed yet. Please reply YES on WhatsApp to confirm it."
        )
    else:
        session.stage = ORDERING

    if not reply:
        reply = "Sorry, could you repeat that?"

    _save_messages(session, history + new_messages)
    db.commit()
    return TurnResult(reply, review_sent=ctx.review_sent, order_id=order.id if order else None)


def build_summary_message(name: str | None, order: Order) -> str:
    """The order summary sent on WhatsApp for the YES/NO confirmation."""
    return (
        f"Order summary for {name or 'you'}:\n"
        f"{order_summary(order)}\n\n"
        "Reply YES to confirm or NO to cancel. To change anything, just tell me."
    )


def start_call_greeting(db: Session, phone: str) -> str:
    """Greeting at the start of a phone call (deterministic, so the caller hears it instantly)."""
    phone = normalize_phone(phone)
    customer = get_or_create_customer(db, phone)
    session = _lock_session(db, phone)
    _reset(session)
    session.last_channel = "voice"
    restaurant = load_menu().get("restaurant", "our restaurant")
    if customer.name:
        greeting = (f"Hi, thanks for calling {restaurant}! Am I speaking with {customer.name}? "
                    "Please tell me your full name.")
    else:
        greeting = f"Hi, thanks for calling {restaurant}! Can I have your full name, please?"
    _save_messages(session, [AIMessage(greeting)])
    db.commit()
    return greeting
