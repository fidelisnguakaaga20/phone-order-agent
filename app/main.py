from contextlib import asynccontextmanager

from fastapi import FastAPI
from app.core import db
from app.core.config import settings
from app.core.db import Base
from app.models import customer, order, order_event  # noqa: F401  (register tables before create_all)

from app.routes.twilio_voice import router as twilio_voice_router
from app.routes.twilio_whatsapp import router as twilio_whatsapp_router  # ///

@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Create any missing tables on startup (Alembic migrations will replace this later).
    # Uses the module attribute so tests can swap the engine.
    Base.metadata.create_all(bind=db.engine)
    yield


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)


@app.get("/health")
def health():
    return {"ok": True}


app.include_router(twilio_voice_router)
app.include_router(twilio_whatsapp_router)  # ///
