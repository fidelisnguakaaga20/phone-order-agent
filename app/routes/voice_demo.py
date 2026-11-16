"""
Browser test calls: a private web page that calls the voice agent through Twilio from the laptop
microphone, so the voice conversation can be tested and demoed without buying a phone number.

  GET  /voice-demo?key=<DEMO_PAGE_KEY>   the page
  POST /voice-demo/token                 short-lived Twilio access token for the browser

The browser's identity encodes the caller's WhatsApp number ("p2348012345678"), so the call is
handled exactly like a phone call from that number (same customer, same WhatsApp summary).
The page and the token are protected by DEMO_PAGE_KEY: without it nobody can place calls on the account.
"""
import hmac
import re

from fastapi import APIRouter, Form, HTTPException
from fastapi.responses import HTMLResponse

from app.core.config import settings

router = APIRouter(prefix="/voice-demo", tags=["voice-demo"])

TOKEN_TTL_SECONDS = 3600
VOICE_SDK_URL = "https://cdn.jsdelivr.net/npm/@twilio/voice-sdk@2.18.5/dist/twilio.min.js"


def _check_key(key: str) -> None:
    expected = settings.DEMO_PAGE_KEY or ""
    if not expected or not hmac.compare_digest(key or "", expected):
        raise HTTPException(status_code=404)  # look like nothing is here


def identity_for_phone(phone: str) -> str:
    """'+234 801 234 5678' -> 'p2348012345678' (Twilio identities allow letters, digits, underscore)."""
    digits = re.sub(r"\D", "", phone or "")
    if not 8 <= len(digits) <= 15:
        raise HTTPException(status_code=400, detail="Enter your WhatsApp number with country code, e.g. +2348012345678")
    return "p" + digits


@router.post("/token")
def token(key: str = Form(...), phone: str = Form(...)):
    _check_key(key)
    missing = [n for n in ("TWILIO_ACCOUNT_SID", "TWILIO_API_KEY_SID", "TWILIO_API_KEY_SECRET", "TWILIO_TWIML_APP_SID")
               if not getattr(settings, n)]
    if missing:
        raise HTTPException(status_code=500, detail="Missing in .env: " + ", ".join(missing))

    from twilio.jwt.access_token import AccessToken
    from twilio.jwt.access_token.grants import VoiceGrant

    identity = identity_for_phone(phone)
    tok = AccessToken(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_API_KEY_SID, settings.TWILIO_API_KEY_SECRET,
                      identity=identity, ttl=TOKEN_TTL_SECONDS)
    tok.add_grant(VoiceGrant(outgoing_application_sid=settings.TWILIO_TWIML_APP_SID, incoming_allow=False))
    return {"token": tok.to_jwt(), "identity": identity}


@router.get("", response_class=HTMLResponse)
def page(key: str = ""):
    _check_key(key)
    return HTMLResponse(PAGE_HTML.replace("__SDK__", VOICE_SDK_URL))


PAGE_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Voice Order Test</title>
<style>
  :root { --bg:#f6f7f9; --card:#fff; --text:#1d2330; --muted:#5f6b7a; --accent:#0b6bcb; --ok:#1a7f37; --bad:#c62828; --line:#dde2e8; }
  @media (prefers-color-scheme: dark) { :root { --bg:#12151b; --card:#1b2029; --text:#e8ecf2; --muted:#9aa6b5; --accent:#4c9bf0; --ok:#4cc26b; --bad:#ef6b6b; --line:#2c3440; } }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font:16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
  main { max-width:520px; margin:40px auto; padding:0 16px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:24px; }
  h1 { font-size:22px; margin:0 0 4px; }
  p.sub { color:var(--muted); margin:0 0 20px; }
  label { display:block; font-weight:600; margin-bottom:6px; }
  input { width:100%; padding:12px; font-size:16px; border:1px solid var(--line); border-radius:8px; background:var(--bg); color:var(--text); }
  .row { display:flex; gap:12px; margin-top:16px; }
  button { flex:1; padding:14px; font-size:17px; font-weight:600; border:0; border-radius:8px; cursor:pointer; color:#fff; }
  #call { background:var(--ok); } #hang { background:var(--bad); }
  button:disabled { opacity:.45; cursor:not-allowed; }
  #status { margin-top:18px; padding:12px; border-radius:8px; background:var(--bg); border:1px solid var(--line); min-height:48px; }
  ol { color:var(--muted); padding-left:20px; margin:20px 0 0; }
</style>
</head>
<body>
<main>
  <div class="card">
    <h1>Voice order test</h1>
    <p class="sub">Talk to the ordering agent through Twilio from this computer's microphone.</p>
    <label for="phone">Your WhatsApp number (with country code)</label>
    <input id="phone" type="tel" placeholder="+2348012345678" autocomplete="tel">
    <div class="row">
      <button id="call">Call</button>
      <button id="hang" disabled>Hang up</button>
    </div>
    <div id="status" role="status">Ready.</div>
    <ol>
      <li>Use headphones if you can, so the agent doesn't hear itself.</li>
      <li>Allow microphone access when the browser asks.</li>
      <li>At the end, the order summary arrives on your WhatsApp: reply YES there.</li>
    </ol>
  </div>
</main>
<script src="__SDK__"></script>
<script>
  const key = new URLSearchParams(location.search).get("key") || "";
  const $ = (id) => document.getElementById(id);
  const status = (t) => { $("status").textContent = t; };
  try { $("phone").value = localStorage.getItem("voiceTestPhone") || ""; } catch (e) {}
  let device = null, call = null;

  $("call").onclick = async () => {
    const phone = $("phone").value.trim();
    if (!phone) { status("Enter your WhatsApp number first."); return; }
    try { localStorage.setItem("voiceTestPhone", phone); } catch (e) {}
    $("call").disabled = true;
    status("Getting permission from Twilio...");
    try {
      const res = await fetch("/voice-demo/token", { method: "POST",
        body: new URLSearchParams({ key, phone }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || ("HTTP " + res.status));
      device = new Twilio.Device(data.token, { logLevel: "warn", codecPreferences: ["opus", "pcmu"] });
      device.on("error", (e) => { status("Twilio error " + (e.code || "") + ": " + e.message); reset(); });
      status("Connecting...");
      call = await device.connect();
      call.on("accept", () => { status("Connected. Speak when the agent finishes talking."); $("hang").disabled = false; });
      call.on("disconnect", () => { status("Call ended. Check WhatsApp for the order summary."); reset(); });
      call.on("cancel", () => { status("Call cancelled."); reset(); });
      call.on("error", (e) => { status("Call error " + (e.code || "") + ": " + e.message); reset(); });
    } catch (e) {
      status("Could not start the call: " + e.message);
      reset();
    }
  };
  $("hang").onclick = () => { if (call) call.disconnect(); };
  function reset() {
    $("call").disabled = false; $("hang").disabled = true;
    if (device) { try { device.destroy(); } catch (e) {} device = null; }
    call = null;
  }
</script>
</body>
</html>
"""
