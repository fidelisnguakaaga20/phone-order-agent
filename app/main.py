from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.core import db
from app.core.config import settings
from app.core.db import Base
from app.models import conversation, customer, order, order_event  # noqa: F401  (register tables before create_all)

from app.routes.twilio_voice import router as twilio_voice_router
from app.routes.twilio_whatsapp import router as twilio_whatsapp_router


def _upgrade_schema() -> None:
    """
    Create missing tables, and add columns introduced after the first release to existing
    Postgres tables. (Alembic migrations will replace this before production.)
    """
    Base.metadata.create_all(bind=db.engine)
    if db.engine.dialect.name == "postgresql":
        with db.engine.begin() as conn:
            conn.execute(text("ALTER TABLE customers ADD COLUMN IF NOT EXISTS default_address VARCHAR(255)"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _upgrade_schema()  # uses db.engine via the module so tests can swap the engine
    yield


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)


@app.get("/health")
def health():
    return {"ok": True}


app.include_router(twilio_voice_router)
app.include_router(twilio_whatsapp_router)
