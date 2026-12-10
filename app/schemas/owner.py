import re

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

PINCODE_RE = re.compile(r"[1-9]\d{5}")


def _clean_text(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("This field cannot be empty")
    return v


class ProfileCreate(BaseModel):
    name: str = Field(max_length=100)
    email: EmailStr = Field(max_length=255)
    address: str = Field(max_length=255)
    city: str = Field(max_length=100)
    pincode: str

    @field_validator("name", "address", "city")
    @classmethod
    def clean_text(cls, v: str) -> str:
        return _clean_text(v)

    @field_validator("email")
    @classmethod
    def lower_email(cls, v: str) -> str:
        return v.lower()

    @field_validator("pincode")
    @classmethod
    def check_pincode(cls, v: str) -> str:
        v = v.strip()
        if not PINCODE_RE.fullmatch(v):
            raise ValueError("Pin code must be exactly 6 digits")
        return v


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = Field(None, max_length=255)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    pincode: str | None = None

    @field_validator("name", "address", "city")
    @classmethod
    def clean_text(cls, v: str | None) -> str | None:
        return None if v is None else _clean_text(v)

    @field_validator("email")
    @classmethod
    def lower_email(cls, v: str | None) -> str | None:
        return None if v is None else v.lower()

    @field_validator("pincode")
    @classmethod
    def check_pincode(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not PINCODE_RE.fullmatch(v):
            raise ValueError("Pin code must be exactly 6 digits")
        return v

    @model_validator(mode="after")
    def at_least_one(self):
        if any(getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError("Profile fields cannot be cleared")
        if not self.model_fields_set:
            raise ValueError("Send at least one field to update")
        return self


class ProfileOut(BaseModel):
    phone: str | None
    name: str | None
    email: str | None
    email_verified: bool
    has_password: bool
    address: str | None
    city: str | None
    pincode: str | None
    is_profile_complete: bool
