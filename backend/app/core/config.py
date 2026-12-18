from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # ---------------------------------
    # DATABASE CONFIGURATION
    # ---------------------------------

    mongodb_uri: str = Field(
        ...,
        description="MongoDB Atlas connection URI",
    )

    mongodb_database: str = "studynearby"

    # ---------------------------------
    # JWT AUTHENTICATION
    # ---------------------------------

    secret_key: str = Field(
        ..., min_length=32, description="Secret key used for JWT signing"
    )

    jwt_algorithm: str = "HS256"

    access_token_expire_minutes: int = Field(default=60, gt=0, le=1440)

    # ---------------------------------
    # FRONTEND / CORS CONFIGURATION
    # ---------------------------------

    frontend_origins: str = "http://localhost:5173"

    # ---------------------------------
    # MARKETPLACE CONFIGURATION
    # ---------------------------------

    commission_rate_percent: int = Field(default=10, ge=0, le=100)

    # ---------------------------------
    # SUPPORT ADMIN / EMAIL CONFIGURATION
    # ---------------------------------

    support_admin_emails: str = ""

    support_smtp_host: str = ""

    support_smtp_port: int = Field(default=587, ge=1, le=65535)

    support_smtp_username: str = ""

    support_smtp_password: str = ""

    support_smtp_from: str = ""

    support_smtp_use_tls: bool = True
    
    brevo_api_key: str = ""
    brevo_from_email: str = ""
    brevo_from_name: str = "StudyNearby"
    brevo_reply_to: str = ""

    # ---------------------------------
    # PAYMENT CONFIGURATION
    # ---------------------------------

    payment_provider: str = "mock"

    razorpay_key_id: str = ""

    razorpay_key_secret: str = ""

    razorpay_webhook_secret: str = ""

    razorpay_api_base: str = "https://api.razorpay.com/v1"

    # ---------------------------------
    # PYDANTIC SETTINGS
    # ---------------------------------

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------------------------------
    # CORS ORIGINS
    # ---------------------------------

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip().rstrip("/")
            for origin in self.frontend_origins.split(",")
            if origin.strip()
        ]

    @property
    def support_admin_email_list(self) -> list[str]:
        return [
            email.strip().lower()
            for email in self.support_admin_emails.split(",")
            if email.strip()
        ]

    @property
    def razorpay_test_mode(self) -> bool:
        return (
            self.payment_provider.strip().lower() == "razorpay"
            and self.razorpay_key_id.startswith("rzp_test_")
            and bool(self.razorpay_key_secret)
        )


# ---------------------------------
# GLOBAL SETTINGS INSTANCE
# ---------------------------------

settings = Settings()
