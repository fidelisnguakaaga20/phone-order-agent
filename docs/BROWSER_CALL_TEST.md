# Browser test call (no phone number needed)

Talk to the voice ordering agent from your computer's microphone. The call goes through
Twilio's voice platform into the same webhooks a real phone call uses (speech recognition,
AI agent, WhatsApp summary), so you can test or demo the voice flow before buying a number.

## One-time setup in the Twilio Console

### 1. Create an API key
1. Open https://console.twilio.com/us1/account/keys-credentials/api-keys
2. **Create API key** → Friendly name `voice-demo` → Key type **Standard** → **Create**.
3. Copy the **SID** (starts with `SK`) and the **Secret** (shown only once) into `.env`:
   ```
   TWILIO_API_KEY_SID=SK...
   TWILIO_API_KEY_SECRET=...
   ```

### 2. Create a TwiML App (tells Twilio where browser calls go)
1. Twilio Console → **Phone Numbers → Manage → TwiML apps** → **Create new TwiML App**
   (or open https://console.twilio.com/us1/develop/phone-numbers/manage/twiml-apps).
2. Friendly name: `voice-demo`
3. **Voice Configuration → Request URL**: `<PUBLIC_BASE_URL>/twilio/voice/incoming`, method **HTTP POST**.
   Example: `https://interannular-unhittable-roosevelt.ngrok-free.dev/twilio/voice/incoming`
4. **Save**, open the app again and copy its **SID** (starts with `AP`) into `.env`:
   ```
   TWILIO_TWIML_APP_SID=AP...
   ```

### 3. Page key
`DEMO_PAGE_KEY` in `.env` is a long random secret. The page only opens with it, so nobody else
can place calls on your account. Keep the full page URL private.

Restart the app after editing `.env`.

## Making a test call

1. App and ngrok running (`PUBLIC_BASE_URL` must match the ngrok address).
2. WhatsApp: send `join <your sandbox code>` to the Sandbox number if you haven't messaged it in
   the last few days (the order summary is sent there at the end of the call).
3. Open `<PUBLIC_BASE_URL>/voice-demo?key=<DEMO_PAGE_KEY>` in Chrome.
4. Enter your WhatsApp number with country code, click **Call**, allow the microphone.
5. Order by voice. When the order is complete the agent sends the summary to WhatsApp and ends
   the call. Reply **YES** on WhatsApp to confirm.

Use headphones so the agent doesn't hear its own voice.

## Notes
- On a Twilio **trial** account Twilio may play a short "trial account" message first.
- Each call uses a little Twilio credit (voice minutes, speech recognition, text-to-speech).
