"""WhatsApp webhook: every incoming message is one conversation turn for that phone number."""
import logging
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.agent.conversation import handle_turn
from app.core.db import get_db
from app.core.twilio_security import verify_twilio_request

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
    from_number = str(form.get("From", "")).strip()   # "whatsapp:+E164"
    body = str(form.get("Body", "")).strip()
    log.info("whatsapp_incoming", extra={"sid": str(form.get("MessageSid", ""))})

    # The agent call is blocking (LLM + DB); run it in a worker thread so other customers aren't blocked.
    from starlette.concurrency import run_in_threadpool
    result = await run_in_threadpool(handle_turn, db, from_number, "whatsapp", body)
    return twiml_message(result.reply)
