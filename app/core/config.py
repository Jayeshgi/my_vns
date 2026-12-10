from typing import Literal
from uuid import UUID

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    app_env: Literal["development", "test", "production"] = "development"
    dev_calls_all_plans: bool = False
    sms_provider: Literal["mock", "twilio"] = "mock"
    payment_provider: Literal["mock", "razorpay"] = "mock"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl"] = "starttls"
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    admin_user_ids: set[UUID] = set()
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    dev_web_origins: list[str] = []
    app_name: str = "Vehicle Number Service"
    database_url: str
    redis_url: str
    jwt_secret: str
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7

    @model_validator(mode="after")
    def validate_providers(self):
        if self.jwt_expire_minutes <= 0:
            raise ValueError("JWT expiry must be positive")
        if self.app_env == "production":
            minimum = int(self.jwt_algorithm[2:]) // 8
            if (
                len(self.jwt_secret.strip().encode()) < minimum
                or self.jwt_secret == "replace-with-a-long-random-development-secret"
            ):
                raise ValueError("Configure a unique production JWT signing secret")
        if self.payment_provider == "razorpay" and not all(
            v.strip()
            for v in (
                self.razorpay_key_id,
                self.razorpay_key_secret,
                self.razorpay_webhook_secret,
            )
        ):
            raise ValueError(
                "Razorpay requires a key ID, API secret and webhook secret"
            )
        if self.app_env == "production" and not self.smtp_host.strip():
            raise ValueError("Production sign-in requires an SMTP provider")
        if self.sms_provider == "twilio" and not all(
            v.strip()
            for v in (self.twilio_from, self.twilio_account_sid, self.twilio_auth_token)
        ):
            raise ValueError(
                "Twilio requires an account SID, auth token and approved sender"
            )
        if any(
            (self.smtp_host, self.smtp_username, self.smtp_password, self.smtp_from)
        ) and not all(
            v.strip()
            for v in (
                self.smtp_host,
                self.smtp_username,
                self.smtp_password,
                self.smtp_from,
            )
        ):
            raise ValueError(
                "Email requires an SMTP host, username, password and approved From address"
            )
        return self


settings = Settings()
