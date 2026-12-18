from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


SupportStatus = Literal["open", "in_progress", "resolved"]


class SupportTicketMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=5000)

    @field_validator("body")
    @classmethod
    def trim_body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank.")
        return value


class SupportTicketStatusUpdate(BaseModel):
    status: SupportStatus


class AdminUserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    email: EmailStr | None = None
    city: str | None = Field(default=None, min_length=2, max_length=100)
    locality: str | None = Field(default=None, max_length=120)
    bio: str | None = Field(default=None, max_length=1000)
    skills: str | None = Field(default=None, max_length=500)
    hourly_rate: int | None = Field(default=None, ge=0, le=100000)

    @field_validator("full_name", "city")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value

    @field_validator("locality", "bio", "skills")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class AdminUserStatusUpdate(BaseModel):
    is_active: bool
