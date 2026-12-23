from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator

Role = Literal["student", "helper"]


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: Role
    city: str = Field(min_length=2, max_length=100)
    locality: str | None = Field(default=None, max_length=120)

    @field_validator("full_name", "city")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class EmailOtpRequest(BaseModel):
    email: EmailStr


class EmailOtpVerifyRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class PayoutOnboardingRequest(BaseModel):
    pan: str = Field(pattern=r"^[A-Z]{5}\d{4}[A-Z]$")
    phone: str = Field(pattern=r"^\+?\d{8,15}$")
    beneficiary_name: str = Field(min_length=4, max_length=200)
    account_number: str = Field(pattern=r"^\d{8,20}$")
    ifsc: str = Field(pattern=r"^[A-Z]{4}0[A-Z0-9]{6}$")
    terms_accepted: Literal[True]

    @field_validator("pan", "ifsc", mode="before")
    @classmethod
    def uppercase_codes(cls, value: str) -> str:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("beneficiary_name")
    @classmethod
    def strip_beneficiary_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Beneficiary name cannot be blank")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: str
    full_name: str
    email: EmailStr
    role: Role
    is_support_admin: bool = False
    city: str
    locality: str | None = None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ProfilePortfolioItem(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    url: HttpUrl
    description: str | None = Field(default=None, max_length=500)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Portfolio item title cannot be blank")
        return value

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ProfileUpdate(BaseModel):
    bio: str | None = Field(default=None, max_length=1000)
    skills: str | None = Field(default=None, max_length=500)
    experience: str | None = Field(default=None, max_length=1000)
    availability: Literal[
        "available_now", "available_this_week", "unavailable"
    ] | None = None
    portfolio: list[ProfilePortfolioItem] | None = Field(default=None, max_length=10)
    hourly_rate: int | None = Field(default=None, ge=0, le=100000)


class ProfileResponse(BaseModel):
    bio: str | None = None
    skills: str | None = None
    experience: str | None = None
    availability: Literal[
        "available_now", "available_this_week", "unavailable"
    ] | None = None
    portfolio: list[ProfilePortfolioItem] = Field(default_factory=list)
    hourly_rate: int | None = None
    rating_average: float | None = None
    rating_count: int = 0
