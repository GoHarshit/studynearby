from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class RequestCreate(BaseModel):
    title: str = Field(min_length=4, max_length=160)
    description: str = Field(min_length=10, max_length=5000)
    category: str = Field(min_length=2, max_length=80)
    budget_min_rupees: int | None = Field(default=None, ge=0, le=100000)
    budget_max_rupees: int | None = Field(default=None, ge=1, le=100000)
    deadline: datetime | None = None


class DealCreate(BaseModel):
    amount_rupees: int = Field(ge=1, le=100000)
    scope: str
    deadline: datetime | None = None


class DealOut(BaseModel):
    id: int
    request_id: int
    student_id: int
    helper_id: int
    amount_paise: int
    scope: str
    deadline: datetime | None
    status: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class PaymentVerify(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str
