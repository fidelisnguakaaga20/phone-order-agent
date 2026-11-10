from fastapi import FastAPI
from app.core.config import settings
from app.core.db import engine, Base
from app import models  # noqa: F401

from app.routes.twilio_voice import router as twilio_voice_router
from app.routes.twilio_whatsapp import router as twilio_whatsapp_router  # ///

app = FastAPI(title=settings.APP_NAME)


@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)


@app.get("/health")
def health():
    return {"ok": True}


app.include_router(twilio_voice_router)
app.include_router(twilio_whatsapp_router)  # ///

print("LOADED ROUTES:", [r.path for r in app.router.routes])
