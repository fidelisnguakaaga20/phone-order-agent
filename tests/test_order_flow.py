from app.models.order import Order, OrderStatus
from app.models.order_event import OrderEvent
from app.services import order_service
from tests.conftest import signed_post

PHONE = "+15550001111"
ORDER_SPEECH = "2 pepperoni pizza and 1 coke deliver to 12 main street pay cash"


def place_order(client, phone=PHONE, speech=ORDER_SPEECH):
    return signed_post(client, "/twilio/voice/gather", {"From": phone, "CallSid": "CA1", "SpeechResult": speech})


def events(db, order_id):
    return [e.event_type for e in db.query(OrderEvent).filter_by(order_id=order_id).order_by(OrderEvent.id)]


# --- Twilio signature check ---------------------------------------------------------------

def test_unsigned_request_is_rejected(client):
    r = client.post("/twilio/whatsapp/incoming", data={"From": "whatsapp:" + PHONE, "Body": "YES"})
    assert r.status_code == 403


def test_wrong_signature_is_rejected(client):
    r = client.post(
        "/twilio/whatsapp/incoming",
        data={"From": "whatsapp:" + PHONE, "Body": "YES"},
        headers={"X-Twilio-Signature": "forged"},
    )
    assert r.status_code == 403


def test_signed_request_is_accepted(client):
    r = signed_post(client, "/twilio/whatsapp/incoming", {"From": "whatsapp:" + PHONE, "Body": "hello"})
    assert r.status_code == 200
    assert "No pending draft order" in r.text


# --- Order items are stored ---------------------------------------------------------------

def test_order_items_are_saved(client, db):
    assert place_order(client).status_code == 200
    order = db.query(Order).one()
    assert [(i.name, i.qty, i.unit_price_cents) for i in order.items] == [
        ("pepperoni pizza", 2, 1500),
        ("coke", 1, 300),
    ]
    assert order.total_cents == 3300


# --- Email: payload, success, failure + retry ---------------------------------------------

def test_yes_sends_email_with_items_and_customer(client, db, monkeypatch):
    sent = []
    monkeypatch.setattr(order_service, "send_order_email", lambda p: (sent.append(p), (True, "ok"))[1])

    place_order(client)
    r = signed_post(client, "/twilio/whatsapp/incoming", {"From": "whatsapp:" + PHONE, "Body": "yes"})

    assert "Confirmed" in r.text
    order = db.query(Order).one()
    assert order.status == OrderStatus.CONFIRMED
    assert len(sent) == 1
    payload = sent[0]
    assert payload["customer_phone"] == PHONE
    assert payload["items"][0] == {"name": "pepperoni pizza", "qty": 2, "unit_price_cents": 1500}
    assert payload["total_cents"] == 3300
    assert events(db, order.id)[-1] == "EMAIL_SENT"


def test_failed_email_is_recorded_as_failed_and_can_be_retried(client, db, monkeypatch):
    monkeypatch.setattr(order_service, "send_order_email", lambda p: (False, "smtp down"))
    place_order(client)
    signed_post(client, "/twilio/whatsapp/incoming", {"From": "whatsapp:" + PHONE, "Body": "YES"})

    order = db.query(Order).one()
    assert "EMAIL_FAILED" in events(db, order.id)
    assert "EMAIL_SENT" not in events(db, order.id)

    # Retry succeeds and is recorded once; a further call does not send again.
    calls = []
    monkeypatch.setattr(order_service, "send_order_email", lambda p: (calls.append(1), (True, "ok"))[1])
    assert order_service.send_confirmation_email(db, order) is True
    assert order_service.send_confirmation_email(db, order) is True
    assert len(calls) == 1
    assert events(db, order.id).count("EMAIL_SENT") == 1


def test_no_cancels_order(client, db):
    place_order(client)
    r = signed_post(client, "/twilio/whatsapp/incoming", {"From": "whatsapp:" + PHONE, "Body": "NO"})
    assert "Cancelled" in r.text
    assert db.query(Order).one().status == OrderStatus.CANCELLED


def test_other_number_cannot_confirm(client, db):
    place_order(client)
    r = signed_post(client, "/twilio/whatsapp/incoming", {"From": "whatsapp:+15559999999", "Body": "YES"})
    assert "No pending draft order" in r.text
    assert db.query(Order).one().status == OrderStatus.DRAFT


# --- TwiML stays valid XML ------------------------------------------------------------------

def test_reply_text_is_xml_escaped(client):
    from app.routes.twilio_whatsapp import twiml_message
    body = twiml_message("Fish & chips <large>").body.decode()
    assert "Fish &amp; chips &lt;large&gt;" in body
