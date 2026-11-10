"""
Test setup: in-memory SQLite database, fake Twilio auth token, nothing is sent to Twilio or SMTP.
Environment variables override .env, so real keys in .env are never used by the tests.
"""
import os

os.environ.update(
    TWILIO_ACCOUNT_SID="",          # WhatsApp sending disabled
    TWILIO_AUTH_TOKEN="test_auth_token",
    TWILIO_VALIDATE_SIGNATURE="true",
    PUBLIC_BASE_URL="https://example.test",
    SMTP_HOST="",                   # email disabled unless a test mocks it
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.core.db as dbm  # noqa: E402

dbm.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
dbm.SessionLocal = sessionmaker(bind=dbm.engine, autoflush=False)

from app.core.twilio_security import compute_signature  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    dbm.Base.metadata.drop_all(bind=dbm.engine)
    with TestClient(app) as c:  # startup creates the tables
        yield c


@pytest.fixture()
def db():
    s = dbm.SessionLocal()
    yield s
    s.close()


def signed_post(client, path: str, data: dict):
    """POST like Twilio does, with a valid X-Twilio-Signature."""
    sig = compute_signature("test_auth_token", "https://example.test" + path, data)
    return client.post(path, data=data, headers={"X-Twilio-Signature": sig})
