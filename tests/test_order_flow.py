"""
End-to-end tests of the ordering flow with a scripted fake AI (no real LLM, Twilio or email).
The fake agent calls the same tools the real AI uses, so order logic, the YES/NO gate,
customer isolation and the webhooks are all exercised for real.
"""
import pytest
from langchain_core.messages import AIMessage, HumanMessage

import app.agent.conversation as conv
from app.agent.tools import build_tools
from app.models.conversation import ConversationSession
from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.models.order_event import OrderEvent
from app.services import order_service
from tests.conftest import signed_post

A = "+15550001111"
B = "+15550002222"


def scripted_agent(ctx, history):
    """Very small stand-in for the LLM: maps the customer's words to tool calls."""
    text = next(m.content for m in reversed(history) if isinstance(m, HumanMessage)).lower()
    tools = {t.name: t for t in build_tools(ctx)}
    call = lambda name, **kw: tools[name].invoke(kw)  # noqa: E731
    reply = "How can I help?"
    if text.startswith("my name is "):
        name = text[len("my name is "):]
        result = call("check_customer_name", spoken_name=name)
        if result.startswith("No name"):
            call("register_customer_name", full_name=name)
        reply = "Thanks! What would you like?"
    elif text == "same as last time":
        call("repeat_last_order")
        reply = "Done."
    elif "pepperoni" in text:
        call("add_item", item_name="pepperonis", quantity=2)
        call("add_item", item_name="coke", quantity=1)
        reply = "Got it. Delivery address?"
    elif text.startswith("deliver to "):
        addr, pay = text[len("deliver to "):].split(", pay ")
        call("set_delivery_address", address=addr)
        call("set_payment_method", method=pay)
        reply = "Anything else?"
    elif text.startswith("change address to "):
        call("set_delivery_address", address=text[len("change address to "):])
        reply = "Address updated."
    elif text in ("that's all", "send it"):
        result = call("send_order_for_confirmation")
        reply = "Here is your order:" if result.startswith("Summary sent") else result
    return [AIMessage(reply)]


OUTBOX: list[tuple[str, str]] = []   # WhatsApp messages the app sent: (to, body)


@pytest.fixture(autouse=True)
def fake_ai_and_email(monkeypatch):
    import app.routes.twilio_whatsapp as wa_route
    monkeypatch.setattr(conv, "run_agent", scripted_agent)
    OUTBOX.clear()
    monkeypatch.setattr(wa_route, "send_whatsapp_message", lambda to, body: (OUTBOX.append((to, body)), (True, "SM"))[1])
    sent = []
    monkeypatch.setattr(order_service, "send_order_email", lambda p: (sent.append(p), (True, "ok"))[1])
    return sent


def wa(client, phone, body):
    """Send a WhatsApp message like Twilio does; return the app's answer (sent back via the REST API)."""
    before = len(OUTBOX)
    r = signed_post(client, "/twilio/whatsapp/incoming", {"From": "whatsapp:" + phone, "Body": body})
    assert r.status_code == 200, r.text
    assert "<Message>" not in r.text          # webhook only acknowledges
    replies = [b for to, b in OUTBOX[before:] if to.endswith(phone)]
    assert len(replies) == 1, OUTBOX[before:]
    return replies[0]


def place_full_order(client, phone=A, name="john smith"):
    wa(client, phone, f"my name is {name}")
    wa(client, phone, "2 pepperoni pizzas and a coke")
    wa(client, phone, "deliver to 12 main street, pay cash")
    return wa(client, phone, "that's all")


def events(db, order_id):
    return [e.event_type for e in db.query(OrderEvent).filter_by(order_id=order_id).order_by(OrderEvent.id)]


# --- Twilio signature check ------------------------------------------------------------------

def test_unsigned_request_is_rejected(client):
    r = client.post("/twilio/whatsapp/incoming", data={"From": "whatsapp:" + A, "Body": "YES"})
    assert r.status_code == 403


def test_wrong_signature_is_rejected(client):
    r = client.post("/twilio/whatsapp/incoming", data={"From": "whatsapp:" + A, "Body": "YES"},
                    headers={"X-Twilio-Signature": "forged"})
    assert r.status_code == 403


# --- Full WhatsApp conversation ----------------------------------------------------------------

def test_full_order_yes_confirms_emails_and_saves_address(client, db, fake_ai_and_email):
    summary = place_full_order(client)
    assert "Order summary for John Smith" in summary
    assert "2 x pepperoni pizza" in summary and "1 x coke" in summary
    assert "Total: $33.00" in summary and "Reply YES" in summary

    reply = wa(client, A, "Yes")
    assert "Confirmed" in reply and "Can I save" in reply

    order = db.query(Order).one()
    assert order.status == OrderStatus.CONFIRMED
    assert [(i.name, i.qty) for i in order.items] == [("pepperoni pizza", 2), ("coke", 1)]
    assert "EMAIL_SENT" in events(db, order.id)
    email = fake_ai_and_email[0]
    assert email["customer_name"] == "John Smith" and email["total_cents"] == 3300

    assert "Saved" in wa(client, A, "yes")
    db.expire_all()
    assert db.query(Customer).filter_by(phone_number=A).one().default_address == "12 main street"


def test_no_cancels(client, db):
    place_full_order(client)
    assert "cancelled" in wa(client, A, "NO").lower()
    assert db.query(Order).one().status == OrderStatus.CANCELLED


def test_yes_before_summary_does_not_confirm(client, db):
    wa(client, A, "my name is john smith")
    wa(client, A, "2 pepperoni pizzas")
    wa(client, A, "yes")                       # no summary sent yet -> goes to the agent, not the gate
    assert db.query(Order).one().status == OrderStatus.DRAFT


def test_change_after_summary_requires_new_summary(client, db):
    place_full_order(client)
    wa(client, A, "change address to 5 oak avenue")
    wa(client, A, "yes")                       # not a confirmation: the order was changed
    order = db.query(Order).one()
    assert order.status == OrderStatus.DRAFT and order.address == "5 oak avenue"
    assert "5 oak avenue" in wa(client, A, "send it")
    wa(client, A, "yes")
    db.expire_all()
    assert db.query(Order).one().status == OrderStatus.CONFIRMED


def test_cannot_send_summary_with_missing_details(client):
    wa(client, A, "my name is john smith")
    wa(client, A, "2 pepperoni pizzas")
    reply = wa(client, A, "that's all")
    assert "Missing: delivery address, payment method" in reply


# --- Natural YES/NO answers and the "AI said confirmed" bug -------------------------------------

@pytest.mark.parametrize("answer,expected", [
    ("yes", "yes"), ("Yes that's correct", "yes"), ("ok confirm", "yes"), ("yeah go ahead", "yes"),
    ("Yep!", "yes"), ("no", "no"), ("No thanks", "no"), ("cancel it", "no"),
    ("yes but add a coke", None), ("no, change the address", None), ("actually make it three", None),
    ("no that's everything", None), ("no, nothing else", None), ("cancel the order", "no"), ("no I don't want it", "no"),
    ("what time will it arrive?", None),
])
def test_intent_parsing(answer, expected):
    assert conv._intent(answer) == expected


def test_natural_yes_confirms(client, db):
    place_full_order(client)
    assert "Confirmed" in wa(client, A, "yes that's correct")
    assert db.query(Order).one().status == OrderStatus.CONFIRMED


def test_chatting_while_waiting_keeps_order_pending_and_says_so(client, db):
    place_full_order(client)
    reply = wa(client, A, "how long will delivery take?")       # no change to the order
    assert "not placed yet" in reply
    assert db.query(ConversationSession).one().stage == conv.AWAITING_CONFIRMATION
    assert "Confirmed" in wa(client, A, "YES")                   # plain YES still confirms
    db.expire_all()
    assert db.query(Order).one().status == OrderStatus.CONFIRMED


# --- Customers are isolated ----------------------------------------------------------------------

def test_two_customers_do_not_interfere(client, db):
    wa(client, A, "my name is john smith")
    wa(client, B, "my name is mary jones")
    wa(client, A, "2 pepperoni pizzas")
    wa(client, B, "2 pepperoni pizzas")
    wa(client, A, "deliver to 12 main street, pay cash")
    wa(client, B, "deliver to 9 lake road, pay card")
    wa(client, A, "that's all")
    wa(client, B, "that's all")

    wa(client, A, "yes")                       # only A confirms
    orders = {o.customer.phone_number: o for o in db.query(Order).all()}
    assert orders[A].status == OrderStatus.CONFIRMED
    assert orders[B].status == OrderStatus.DRAFT and orders[B].address == "9 lake road"


def test_stranger_yes_does_not_confirm_someone_elses_order(client, db):
    place_full_order(client, A)
    wa(client, "+15559999999", "YES")
    assert db.query(Order).one().status == OrderStatus.DRAFT


# --- Returning customer -------------------------------------------------------------------------

def test_returning_customer_can_repeat_last_order(client, db):
    place_full_order(client)
    wa(client, A, "yes")
    wa(client, A, "no")                        # don't save address -> conversation done
    wa(client, A, "my name is jon smith")      # misheard name still matches by sound
    wa(client, A, "same as last time")
    wa(client, A, "that's all")
    wa(client, A, "yes")
    orders = db.query(Order).order_by(Order.id).all()
    assert len(orders) == 2 and orders[1].status == OrderStatus.CONFIRMED
    assert [(i.name, i.qty) for i in orders[1].items] == [("pepperoni pizza", 2), ("coke", 1)]
    assert orders[1].customer.name == "John Smith"   # name not overwritten


# --- Email failure -------------------------------------------------------------------------------

def test_failed_email_is_recorded_and_retried_once(client, db, monkeypatch):
    monkeypatch.setattr(order_service, "send_order_email", lambda p: (False, "smtp down"))
    place_full_order(client)
    wa(client, A, "yes")
    order = db.query(Order).one()
    assert "EMAIL_FAILED" in events(db, order.id) and "EMAIL_SENT" not in events(db, order.id)

    calls = []
    monkeypatch.setattr(order_service, "send_order_email", lambda p: (calls.append(1), (True, "ok"))[1])
    assert order_service.send_confirmation_email(db, order) is True
    assert order_service.send_confirmation_email(db, order) is True
    assert len(calls) == 1


# --- Voice ---------------------------------------------------------------------------------------

def test_voice_call_greets_listens_and_sends_whatsapp_summary(client, db, monkeypatch):
    import app.routes.twilio_voice as voice
    sent = []
    monkeypatch.setattr(voice, "send_whatsapp_message", lambda to, body: (sent.append((to, body)), (True, "SM1"))[1])

    r = signed_post(client, "/twilio/voice/incoming", {"From": A, "CallSid": "CA1"})
    assert "<Gather" in r.text and "full name" in r.text

    for speech in ("my name is john smith", "2 pepperoni pizzas and a coke", "deliver to 12 main street, pay card"):
        r = signed_post(client, "/twilio/voice/gather", {"From": A, "CallSid": "CA1", "SpeechResult": speech})
        assert "<Gather" in r.text   # conversation continues

    r = signed_post(client, "/twilio/voice/gather", {"From": A, "CallSid": "CA1", "SpeechResult": "that's all"})
    assert "<Hangup/>" in r.text and "WhatsApp" in r.text
    assert sent and sent[0][0] == A and "Total: $33.00" in sent[0][1]

    assert "Confirmed" in wa(client, A, "YES")   # confirmation arrives on WhatsApp
    assert db.query(Order).one().status == OrderStatus.CONFIRMED


def test_voice_empty_speech_reprompts(client):
    r = signed_post(client, "/twilio/voice/gather", {"From": A, "CallSid": "CA1", "SpeechResult": ""})
    assert "<Gather" in r.text and "didn" in r.text


# --- Misc ----------------------------------------------------------------------------------------

def test_reply_text_is_xml_escaped():
    from app.routes.twilio_whatsapp import twiml_message
    assert "Fish &amp; chips &lt;large&gt;" in twiml_message("Fish & chips <large>").body.decode()


def test_session_row_per_phone(client, db):
    wa(client, A, "hello")
    wa(client, A, "hello again")
    wa(client, B, "hi")
    assert db.query(ConversationSession).count() == 2
