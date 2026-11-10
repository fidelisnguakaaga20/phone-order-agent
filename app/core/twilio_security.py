"""
Verify that webhook requests really come from Twilio (X-Twilio-Signature).

Twilio signs each request: HMAC-SHA1(auth_token, full_url + sorted POST params), base64-encoded.
Behind ngrok / a load balancer the URL the app sees differs from the one Twilio called,
so we rebuild it from PUBLIC_BASE_URL.

Validation is skipped only when TWILIO_AUTH_TOKEN is empty (local development without Twilio)
or when TWILIO_VALIDATE_SIGNATURE=false is set explicitly.
"""
import base64
import hashlib
import hmac
import logging

from fastapi import HTTPException, Request

from app.core.config import settings

log = logging.getLogger("twilio.security")


def compute_signature(auth_token: str, url: str, params: dict[str, str]) -> str:
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    digest = hmac.new(auth_token.encode("utf-8"), data.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


def _public_url(request: Request) -> str:
    base = (settings.PUBLIC_BASE_URL or "").strip().rstrip("/")
    if not base:
        return str(request.url)
    url = base + request.url.path
    if request.url.query:
        url += "?" + request.url.query
    return url


async def verify_twilio_request(request: Request) -> None:
    """FastAPI dependency: raises 403 if the Twilio signature is missing or wrong."""
    if not settings.TWILIO_VALIDATE_SIGNATURE or not settings.TWILIO_AUTH_TOKEN:
        return

    signature = request.headers.get("X-Twilio-Signature", "")
    form = await request.form()  # Starlette caches this, so the route can read it again
    params = {k: str(v) for k, v in form.items()}
    expected = compute_signature(settings.TWILIO_AUTH_TOKEN, _public_url(request), params)

    if not signature or not hmac.compare_digest(signature, expected):
        log.warning("twilio_signature_invalid", extra={"path": request.url.path})
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")
