"""Browser test-call page: protected by a key; browser callers are treated as their WhatsApp number."""
import pytest

from app.core.config import settings
from tests.conftest import signed_post


@pytest.fixture()
def demo_settings(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_PAGE_KEY", "secret-key")
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", "AC" + "0" * 32)
    monkeypatch.setattr(settings, "TWILIO_API_KEY_SID", "SK" + "0" * 32)
    monkeypatch.setattr(settings, "TWILIO_API_KEY_SECRET", "api-secret")
    monkeypatch.setattr(settings, "TWILIO_TWIML_APP_SID", "AP" + "0" * 32)


def test_page_hidden_without_correct_key(client, demo_settings):
    assert client.get("/voice-demo").status_code == 404
    assert client.get("/voice-demo?key=wrong").status_code == 404
    r = client.get("/voice-demo?key=secret-key")
    assert r.status_code == 200 and "Twilio.Device" in r.text


def test_page_disabled_when_no_key_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_PAGE_KEY", None)
    assert client.get("/voice-demo?key=").status_code == 404


def test_token_requires_key_and_valid_phone(client, demo_settings):
    assert client.post("/voice-demo/token", data={"key": "wrong", "phone": "+2348012345678"}).status_code == 404
    assert client.post("/voice-demo/token", data={"key": "secret-key", "phone": "123"}).status_code == 400
    r = client.post("/voice-demo/token", data={"key": "secret-key", "phone": "+234 801 234 5678"})
    assert r.status_code == 200
    assert r.json()["identity"] == "p2348012345678" and r.json()["token"].count(".") == 2   # a JWT


def test_browser_caller_is_treated_as_their_whatsapp_number(client, db):
    from app.models.customer import Customer
    r = signed_post(client, "/twilio/voice/incoming", {"From": "client:p2348012345678", "CallSid": "CA9"})
    assert "<Gather" in r.text
    assert db.query(Customer).filter_by(phone_number="+2348012345678").count() == 1
