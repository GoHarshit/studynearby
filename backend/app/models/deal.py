from datetime import datetime, timezone, date
from enum import Enum
from typing import Optional

from pydantic import (
    BaseModel,
    Field,
    ConfigDict,
    field_validator,
    model_validator,
)


# =========================================
# DEAL STATUS
# =========================================


class DealStatus(str, Enum):
    PENDING = "pending"

    PAYMENT_PENDING = "payment_pending"

    ACCEPTED = "accepted"

    REJECTED = "rejected"

    COUNTERED = "countered"

    SUPERSEDED = "superseded"

    WITHDRAWN = "withdrawn"


# =========================================
# BASE DEAL SCHEMA
# =========================================


class DealBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    # All amounts are stored in paise.
    # ₹1000 = 100000 paise.

    amount_paise: int = Field(
        ..., gt=0, le=10_000_000, description="Negotiated amount in paise"
    )

    scope: str = Field(
        ...,
        min_length=5,
        max_length=2000,
        description="Description of work to be delivered",
    )

    deadline: Optional[date] = Field(
        default=None, description="Expected project completion date"
    )

    @field_validator("scope")
    @classmethod
    def validate_scope(cls, value):
        value = value.strip()

        if not value:
            raise ValueError("Work description cannot be empty.")

        return value


# =========================================
# INITIAL OFFER
# =========================================


class DealCreate(DealBase):
    pass


# =========================================
# COUNTER OFFER
# =========================================


class DealCounter(DealBase):
    pass


# =========================================
# DEAL RESPONSE
# =========================================


class DealResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str

    conversation_id: str

    ad_id: str

    sender_id: str

    receiver_id: str

    amount_paise: int

    scope: str

    deadline: Optional[date] = None

    status: DealStatus

    parent_deal_id: Optional[str] = None

    created_at: datetime

    updated_at: datetime


# =========================================
# ACCEPT DEAL RESPONSE
# =========================================


class DealAcceptResponse(BaseModel):
    message: str

    deal_id: str

    status: DealStatus

    order_id: Optional[str] = None


# =========================================
# REJECT DEAL RESPONSE
# =========================================


class DealRejectResponse(BaseModel):
    message: str

    deal_id: str

    status: DealStatus


# =========================================
# CREATE MONGODB DEAL DOCUMENT
# =========================================


def create_deal_document(
    conversation_id: str,
    ad_id: str,
    sender_id: str,
    receiver_id: str,
    deal: DealCreate,
    parent_deal_id: Optional[str] = None,
):
    now = datetime.now(timezone.utc)

    # MongoDB BSON supports datetime, not date.
    deadline_datetime = None

    if deal.deadline:
        deadline_datetime = datetime.combine(
            deal.deadline, datetime.min.time(), tzinfo=timezone.utc
        )

    return {
        "conversation_id": str(conversation_id),
        "ad_id": str(ad_id),
        "sender_id": str(sender_id),
        "receiver_id": str(receiver_id),
        "amount_paise": deal.amount_paise,
        "scope": deal.scope,
        "deadline": deadline_datetime,
        "status": DealStatus.PENDING.value,
        "parent_deal_id": (str(parent_deal_id) if parent_deal_id else None),
        "created_at": now,
        "updated_at": now,
    }
