"""
Voice webhooks: a phone call is a loop of
  Twilio listens (speech-to-text) -> agent replies -> Twilio speaks (text-to-speech) -> listens again.
When the order is ready, the summary is sent to the caller's WhatsApp for YES/NO and the call ends.
"""
import logging
import re
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.agent.conversation import build_summary_message, handle_turn, start_call_greeting
from app.core.config import settings
from app.core.db import get_db
from app.core.twilio_security import verify_twilio_request
from app.models.order import Order
from app.services.menu_service import load_menu
from app.services.whatsapp_service import send_whatsapp_message

router = APIRouter(
    prefix="/twilio/voice",
    tags=["twilio-voice"],
    dependencies=[Depends(verify_twilio_request)],  # only accept requests signed by Twilio
)
log = logging.getLogger("twilio.voice")


def _caller_phone(form) -> str:
    """
    The caller's phone number. Real calls: From="+2348012345678".
    Browser test calls (/voice-demo): From="client:p2348012345678" -> "+2348012345678".
    """
    frm = str(form.get("From", "")).strip()
    m = re.fullmatch(r"client:p(\d{8,15})", frm)
    return "+" + m.group(1) if m else frm


def _abs(path: str) -> str:
    base = (settings.PUBLIC_BASE_URL or "").strip().rstrip("/")
    return f"{base}{path}" if base else path


def _speech_hints() -> str:
    """Menu item names plus common answers, so speech-to-text favors words this caller is likely to say."""
    words = [it["name"] for it in load_menu()["items"]]
    words += ["yes", "no", "that's all", "same as last time", "delivery", "pickup"]
    return escape(", ".join(dict.fromkeys(words)), {'"': "&quot;"})


def _gather_speech_attrs() -> str:
    model = settings.TWILIO_SPEECH_MODEL
    enhanced = ' enhanced="true"' if model == "phone_call" else ""  # Twilio's premium phone_call model
    return f'speechModel="{escape(model)}"{enhanced} hints="{_speech_hints()}"'


def _say(text: str) -> str:
    return f'<Say voice="{settings.TWILIO_VOICE}">{escape(text)}</Say>'


def _listen(prompt: str) -> Response:
    """Speak, then listen for the caller's answer and send it to /gather."""
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Gather input="speech" action="{_abs('/twilio/voice/gather')}" method="POST"
          speechTimeout="auto" {_gather_speech_attrs()} language="en-US" actionOnEmptyResult="true">
    {_say(prompt)}
  </Gather>
</Response>"""
    return Response(content=xml, media_type="text/xml")


def _end(text: str) -> Response:
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  {_say(text)}
  <Hangup/>
</Response>"""
    return Response(content=xml, media_type="text/xml")


@router.post("/incoming")
async def incoming(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    caller = _caller_phone(form)
    greeting = await run_in_threadpool(start_call_greeting, db, caller)
    return _listen(greeting)


@router.post("/gather")
async def gather(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    caller = _caller_phone(form)
    speech = str(form.get("SpeechResult") or "").strip()

    if not speech:
        return _listen("Sorry, I didn't catch that. Could you say it again?")

    result = await run_in_threadpool(handle_turn, db, caller, "voice", speech)

    if result.review_sent and result.order_id:
        order = db.get(Order, result.order_id)
        ok, info = send_whatsapp_message(caller, build_summary_message(order.customer.name, order))
        if ok:
            return _end(f"{result.reply} I've sent the order summary to your WhatsApp. "
                        "Please reply YES there to confirm, or NO to cancel. Thank you for calling!")
        log.warning("whatsapp_summary_failed", extra={"info": info})
        return _end(f"{result.reply} I couldn't send the WhatsApp message right now, "
                    "so please message us on WhatsApp to confirm. Thank you for calling!")

    return _listen(result.reply)
