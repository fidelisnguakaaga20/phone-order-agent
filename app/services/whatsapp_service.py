# app/services/whatsapp_service.py
import logging
import requests
from requests.auth import HTTPBasicAuth

from app.core.config import settings

log = logging.getLogger("twilio.whatsapp")


def _is_configured() -> bool:
    return bool(settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN and settings.TWILIO_WHATSAPP_FROM)


def to_whatsapp(addr: str) -> str:
    """
    Twilio requires whatsapp:+E164 format.
    """
    addr = (addr or "").strip()
    if not addr:
        return addr
    if addr.startswith("whatsapp:"):
        return addr
    return f"whatsapp:{addr}"


def send_whatsapp_message(to_phone: str, body: str) -> tuple[bool, str | None]:
    """
    Sends WhatsApp message via Twilio REST API.
    Returns: (ok, message_sid_or_error)
    """
    if not _is_configured():
        # /// Do not hard-fail. This keeps local tests working without Twilio keys.
        log.warning("whatsapp_not_configured_skip_send", extra={"to": to_phone})
        return False, "Twilio WhatsApp not configured (missing env)."

    to_addr = to_whatsapp(to_phone)
    from_addr = to_whatsapp(settings.TWILIO_WHATSAPP_FROM)

    url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json"

    data = {
        "From": from_addr,
        "To": to_addr,
        "Body": body,
    }

    try:
        resp = requests.post(
            url,
            data=data,
            auth=HTTPBasicAuth(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
            timeout=20,
        )
        if resp.status_code >= 400:
            log.error("whatsapp_send_failed", extra={"status": resp.status_code, "text": resp.text[:300]})
            return False, resp.text

        payload = resp.json()
        sid = payload.get("sid")
        log.info("whatsapp_send_ok", extra={"to": to_phone, "sid": sid})
        return True, sid
    except Exception as e:
        log.exception("whatsapp_send_exception", extra={"err": str(e)})
        return False, str(e)


def build_order_summary_message(order_payload: dict) -> str:
    """
    Human summary used for confirmation.
    """
    items = order_payload.get("items", [])
    address = order_payload.get("address", "")
    payment_method = order_payload.get("payment_method", "")
    total_cents = int(order_payload.get("total_cents", 0))
    total = f"${total_cents/100:.2f}"

    lines = ["Order summary:"]
    for it in items:
        lines.append(f"- {it.get('qty')} x {it.get('name')}")
    lines.append(f"Address: {address}")
    lines.append(f"Payment: {payment_method}")
    lines.append(f"Total: {total}")
    lines.append("")
    lines.append("Reply YES to confirm or NO to cancel.")
    return "\n".join(lines)
