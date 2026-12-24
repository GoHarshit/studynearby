from typing import Literal

from pydantic import BaseModel, Field, field_validator


SupportCategory = Literal[
    "deal",
    "payment",
    "dispute",
    "account",
    "safety",
    "feature_request",
    "other",
]


class SupportTicketCreate(BaseModel):
    category: SupportCategory
    subject: str = Field(..., min_length=5, max_length=150)
    description: str = Field(..., min_length=10, max_length=3000)
    deal_id: str | None = None

    @field_validator("subject", "description")
    @classmethod
    def trim_required_text(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value
