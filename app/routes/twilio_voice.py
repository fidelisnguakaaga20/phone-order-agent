from fastapi import APIRouter, Request, Depends
from fastapi.responses import Response
from xml.sax.saxutils import escape
import logging

from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.twilio_security import verify_twilio_request
from app.services.order_service import process_speech_into_draft
from app.core.config import settings  # ///

router = APIRouter(
    prefix="/twilio/voice",
    tags=["twilio-voice"],
    dependencies=[Depends(verify_twilio_request)],  # only accept requests signed by Twilio
)
log = logging.getLogger("twilio.voice")


def twiml(xml: str) -> Response:
    return Response(content=xml, media_type="text/xml")


def _abs(path: str) -> str:
    # /// Twilio is most reliable with absolute webhook URLs
    base = (settings.PUBLIC_BASE_URL or "").strip().rstrip("/")
    if not base:
        return path
    if not path.startswith("/"):
        path = "/" + path
    return f"{base}{path}"


@router.post("/incoming")
async def incoming(request: Request):
    gather_action = _abs("/twilio/voice/gather")  # ///
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="alice">Hello. Welcome to our restaurant.</Say>
  <Say voice="alice">Please tell me your order after the beep. You can also press 1 for a quick test.</Say>
  <Gather action="{gather_action}" method="POST" input="speech dtmf" timeout="6" speechTimeout="auto" numDigits="1">
    <Say voice="alice">Go ahead.</Say>
  </Gather>
  <Say voice="alice">Sorry, I did not get that. Goodbye.</Say>
  <Hangup/>
</Response>"""
    return twiml(xml)


@router.post("/gather")
async def gather(request: Request, db: Session = Depends(get_db)):
    form = await request.form()

    from_number = str(form.get("From", "")).strip()
    call_sid = str(form.get("CallSid", "")).strip()

    digits = str(form.get("Digits") or "").strip()
    speech = str(form.get("SpeechResult") or "").strip()

    log.info("twilio_gather", extra={"from": from_number, "call_sid": call_sid, "digits": digits, "speech": speech})

    if digits == "1":
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="alice">DTMF received. Test OK.</Say>
  <Hangup/>
</Response>"""
        return twiml(xml)

    if speech:
        ok, msg, _data = process_speech_into_draft(db, from_number, speech)
        if ok:
            xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="alice">{escape(msg)}</Say>
  <Hangup/>
</Response>"""
            return twiml(xml)

        # missing info -> ask again
        xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="alice">{escape(msg)}</Say>
  <Gather action="{_abs('/twilio/voice/gather')}" method="POST" input="speech" timeout="6" speechTimeout="auto">
    <Say voice="alice">Please try again.</Say>
  </Gather>
  <Hangup/>
</Response>"""
        return twiml(xml)

    xml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="alice">Sorry, I did not receive any input.</Say>
  <Hangup/>
</Response>"""
    return twiml(xml)
