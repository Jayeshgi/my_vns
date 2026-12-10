import re
from typing import Literal

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

from app.core.passwords import check_new_password


class OtpRequest(BaseModel):
    phone: str

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, v: str) -> str:
        digits = re.sub(r"\D", "", v)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if not re.fullmatch(r"[6-9]\d{9}", digits):
            raise ValueError("Enter a valid 10-digit Indian mobile number")
        return f"+91{digits}"


class OtpCode(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")


class OtpVerify(OtpRequest, OtpCode):
    pass


class EmailAddress(BaseModel):
    email: EmailStr = Field(max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class EmailOtpRequest(EmailAddress):
    purpose: Literal["sign_in", "sign_up", "set_password"]


class EmailOtpVerify(EmailOtpRequest, OtpCode):
    password: SecretStr | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def validate_password(self):
        if self.purpose in {"sign_up", "set_password"}:
            if self.password is None:
                raise ValueError("Choose a password to continue.")
            check_new_password(self.password.get_secret_value(), self.email)
        elif self.password is not None:
            raise ValueError("Use the password sign-in option.")
        return self


class PasswordLogin(EmailAddress):
    password: SecretStr = Field(min_length=1, max_length=512)


class PasswordChange(BaseModel):
    current_password: SecretStr = Field(min_length=1, max_length=512)
    new_password: SecretStr = Field(min_length=1, max_length=512)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
