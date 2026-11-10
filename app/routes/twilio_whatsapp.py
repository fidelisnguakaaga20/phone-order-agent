# app/routes/twilio_whatsapp.py
from fastapi import APIRouter, Request, Depends
from fastapi.responses import Response
from xml.sax.saxutils import escape
import logging

from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.twilio_security import verify_twilio_request
from app.services.order_service import handle_whatsapp_reply

router = APIRouter(
    prefix="/twilio/whatsapp",
    tags=["twilio-whatsapp"],
    dependencies=[Depends(verify_twilio_request)],  # only accept requests signed by Twilio
)
log = logging.getLogger("twilio.whatsapp")


def twiml_message(text: str) -> Response:
    # Twilio Messaging webhooks accept TwiML. Escape the text so characters like & or < can't break the XML.
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Message>{escape(text)}</Message>
</Response>"""
    return Response(content=xml, media_type="text/xml")


@router.post("/incoming")
async def incoming(request: Request, db: Session = Depends(get_db)):
    form = await request.form()

    from_number = str(form.get("From", "")).strip()   # usually "whatsapp:+1555..."
    body = str(form.get("Body", "")).strip()
    message_sid = str(form.get("MessageSid", "")).strip()

    log.info("whatsapp_incoming", extra={"from": from_number, "sid": message_sid, "body": body})

    ok, reply = handle_whatsapp_reply(db, from_number, body)
    return twiml_message(reply if reply else ("OK" if ok else "Unable to process."))
