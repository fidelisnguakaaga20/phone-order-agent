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
