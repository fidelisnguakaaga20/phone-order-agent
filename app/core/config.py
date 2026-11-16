from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "Phone Order Agent"
    ENV: str = "local"

    # add these inside Settings class

    # /// SMTP Email Config (Stage 5)
    SMTP_HOST: str | None = None
    SMTP_PORT: int | None = None
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM_EMAIL: str | None = None
    SMTP_TO_EMAIL: str | None = None


    # /// Public base URL (ngrok / cloud) used to build absolute Twilio webhook URLs
    PUBLIC_BASE_URL: str | None = None

    # /// Twilio config (dev uses own keys; client plugs theirs later)
    TWILIO_ACCOUNT_SID: str | None = None
    TWILIO_AUTH_TOKEN: str | None = None
    TWILIO_WHATSAPP_FROM: str | None = None  # example: +14155238886 (or your approved sender)
    # Reject webhook requests that are not signed by Twilio (keep True outside local tests)
    TWILIO_VALIDATE_SIGNATURE: bool = True

    # AI model used by the ordering agent. Switch provider in .env, no code changes:
    #   LLM_PROVIDER=groq   + GROQ_API_KEY    (free tier, fast)   e.g. LLM_MODEL=qwen/qwen3.8-27b
    #   LLM_PROVIDER=openai + OPENAI_API_KEY                      e.g. LLM_MODEL=gpt-4o-mini
    LLM_PROVIDER: str = "groq"
    LLM_MODEL: str = "openai/gpt-oss-120b"
    # Tried in order when the main model fails (e.g. free-tier daily limit reached). Empty = no fallback.
    LLM_FALLBACK_MODELS: str = "openai/gpt-oss-20b,qwen/qwen3.8-27b"
    GROQ_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None

    # Browser test calls (/voice-demo page): talk to the voice agent from a laptop microphone through
    # Twilio, without a phone number. Needs an API key + a TwiML App (see docs/BROWSER_CALL_TEST.md).
    TWILIO_API_KEY_SID: str | None = None
    TWILIO_API_KEY_SECRET: str | None = None
    TWILIO_TWIML_APP_SID: str | None = None
    DEMO_PAGE_KEY: str | None = None   # secret in the page URL; the page is disabled when empty

    # Phone call voice and speech recognition (Twilio <Say> / <Gather>)
    TWILIO_VOICE: str = "Polly.Joanna-Neural"
    TWILIO_SPEECH_MODEL: str = "phone_call"

    # A conversation with no new message for this long starts fresh next time
    SESSION_TIMEOUT_MINUTES: int = 120

    DB_HOST: str
    DB_PORT: int
    DB_NAME: str
    DB_USER: str
    DB_PASSWORD: str

    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql+psycopg://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
