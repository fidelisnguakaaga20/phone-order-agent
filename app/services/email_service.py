import json
import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from app.core.config import settings


def send_order_email(order_payload: dict) -> tuple[bool, str]:
    try:
        msg = MIMEMultipart()
        msg["From"] = settings.SMTP_FROM_EMAIL
        msg["To"] = settings.SMTP_TO_EMAIL
        msg["Subject"] = "New Confirmed Order"

        body = json.dumps(order_payload, indent=2)
        msg.attach(MIMEText(body, "plain"))

        context = ssl.create_default_context()

        with smtplib.SMTP(settings.SMTP_HOST, int(settings.SMTP_PORT)) as server:
            server.ehlo()
            server.starttls(context=context)   # critical for Mailtrap
            server.ehlo()
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.sendmail(
                settings.SMTP_FROM_EMAIL,
                settings.SMTP_TO_EMAIL,
                msg.as_string(),
            )

        return True, "Message sent"

    except Exception as e:
        return False, str(e)
