"""
WhatsApp webhook: every incoming message is one conversation turn for that phone number.

Twilio only waits ~15 seconds for a webhook response, and an AI turn can take longer on a
slow connection. So we acknowledge immediately (empty TwiML) and send the agent's answer
afterwards as a normal outbound WhatsApp message via the Twilio REST API.
"""
import logging
from xml.sax.saxutils import escape

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import Response

from app.agent.conversation import handle_turn
from app.core import db as dbm
from app.core.twilio_security import verify_twilio_request
from app.services.whatsapp_service import send_whatsapp_message

router = APIRouter(
    prefix="/twilio/whatsapp",
    tags=["twilio-whatsapp"],
    dependencies=[Depends(verify_twilio_request)],  # only accept requests signed by Twilio
)
log = logging.getLogger("twilio.whatsapp")

EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?>\n<Response></Response>'


def twiml_message(text: str) -> Response:
    """Reply inside the webhook response (kept for simple fixed replies)."""
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Message>{escape(text)}</Message>
</Response>"""
    return Response(content=xml, media_type="text/xml")


def process_message(from_number: str, body: str) -> None:
    """Runs after the webhook has returned: one agent turn, then send the answer."""
    db = dbm.SessionLocal()
    try:
        result = handle_turn(db, from_number, "whatsapp", body)
        reply = result.reply
    except Exception:  # noqa: BLE001 - the customer must always get an answer
        log.exception("whatsapp_turn_failed")
        reply = "Sorry, something went wrong on our side. Please send your message again."
    finally:
        db.close()
    ok, info = send_whatsapp_message(from_number, reply)
    if not ok:
        log.error("whatsapp_reply_failed", extra={"info": info})


@router.post("/incoming")
async def incoming(request: Request, background: BackgroundTasks):
    form = await request.form()
    from_number = str(form.get("From", "")).strip()   # "whatsapp:+E164"
    body = str(form.get("Body", "")).strip()
    log.info("whatsapp_incoming", extra={"sid": str(form.get("MessageSid", ""))})
    background.add_task(process_message, from_number, body)  # sync function -> runs in a worker thread
    return Response(content=EMPTY_TWIML, media_type="text/xml")
