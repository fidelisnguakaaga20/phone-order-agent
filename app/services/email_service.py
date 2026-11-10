"""Send confirmed orders to the restaurant by email: readable text body + JSON file attachment."""
import json
import smtplib
import ssl
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from app.core.config import settings


def _is_configured() -> bool:
    return bool(settings.SMTP_HOST and settings.SMTP_PORT and settings.SMTP_FROM_EMAIL and settings.SMTP_TO_EMAIL)


def _money(cents: int) -> str:
    return f"${int(cents) / 100:.2f}"


def build_order_text(order: dict) -> str:
    """Human-readable version of the order, used as the email body."""
    lines = [
        f"New confirmed order #{order.get('order_id')}",
        "",
        f"Customer: {order.get('customer_name') or '(name not given)'}",
        f"Phone:    {order.get('customer_phone') or ''}",
        "",
        "Items:",
    ]
    for it in order.get("items", []):
        line_total = int(it.get("unit_price_cents", 0)) * int(it.get("qty", 0))
        lines.append(f"  - {it.get('qty')} x {it.get('name')}  ({_money(line_total)})")
    lines += [
        "",
        f"Delivery address: {order.get('address') or ''}",
        f"Payment method:   {order.get('payment_method') or ''}",
        f"Total:            {_money(order.get('total_cents', 0))}",
        "",
        "The full order is attached as a JSON file.",
    ]
    return "\n".join(lines)


def send_order_email(order: dict) -> tuple[bool, str]:
    """Returns (ok, info). Never raises: the caller records failures so they can be retried."""
    if not _is_configured():
        return False, "SMTP not configured (missing env)."
    try:
        msg = MIMEMultipart()
        msg["From"] = settings.SMTP_FROM_EMAIL
        msg["To"] = settings.SMTP_TO_EMAIL
        msg["Subject"] = f"New Confirmed Order #{order.get('order_id')}"

        msg.attach(MIMEText(build_order_text(order), "plain", "utf-8"))

        attachment = MIMEApplication(json.dumps(order, indent=2).encode("utf-8"), _subtype="json")
        attachment.add_header("Content-Disposition", "attachment", filename=f"order_{order.get('order_id')}.json")
        msg.attach(attachment)

        context = ssl.create_default_context()
        with smtplib.SMTP(settings.SMTP_HOST, int(settings.SMTP_PORT), timeout=20) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            if settings.SMTP_USERNAME:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
            server.sendmail(settings.SMTP_FROM_EMAIL, [settings.SMTP_TO_EMAIL], msg.as_string())

        return True, "Message sent"
    except Exception as e:  # noqa: BLE001 - report any SMTP failure to the caller
        return False, str(e)
