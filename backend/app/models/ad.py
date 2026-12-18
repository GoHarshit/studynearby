from datetime import datetime, timezone
from typing import Optional, Literal

from pydantic import (
    BaseModel,
    Field,
    ConfigDict,
    field_validator,
    model_validator,
)


# =========================================
# ADVERTISEMENT STATUS
# =========================================

AdStatus = Literal["open", "paused", "closed"]


# =========================================
# COMMON VALIDATORS
# =========================================


def validate_text(value: str) -> str:
    value = value.strip()

    if not value:
        raise ValueError("This field cannot be empty.")

    return value


# =========================================
# CREATE ADVERTISEMENT
# =========================================


class AdCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(..., min_length=5, max_length=150)

    description: str = Field(..., min_length=20, max_length=5000)

    category: str = Field(..., min_length=2, max_length=100)

    # User enters budget in rupees.
    # MongoDB stores budget in paise.

    budget_min_rupees: Optional[int] = Field(default=None, ge=0, le=100000)

    budget_max_rupees: Optional[int] = Field(default=None, gt=0, le=100000)

    deadline: Optional[datetime] = None

    city: str = Field(..., min_length=2, max_length=100)

    locality: Optional[str] = Field(default=None, max_length=150)

    @field_validator("title", "description", "category", "city")
    @classmethod
    def clean_required_fields(cls, value):
        return validate_text(value)

    @field_validator("locality")
    @classmethod
    def clean_locality(cls, value):
        if value is None:
            return None

        return value.strip() or None

    @model_validator(mode="after")
    def validate_budget(self):
        minimum = self.budget_min_rupees
        maximum = self.budget_max_rupees

        if minimum is not None and maximum is not None:
            if minimum > maximum:
                raise ValueError("Minimum budget cannot exceed maximum budget.")

        return self


# =========================================
# UPDATE ADVERTISEMENT
# =========================================


class AdUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: Optional[str] = Field(default=None, min_length=5, max_length=150)

    description: Optional[str] = Field(default=None, min_length=20, max_length=5000)

    category: Optional[str] = Field(default=None, min_length=2, max_length=100)

    budget_min_rupees: Optional[int] = Field(default=None, ge=0, le=100000)

    budget_max_rupees: Optional[int] = Field(default=None, gt=0, le=100000)

    deadline: Optional[datetime] = None

    locality: Optional[str] = Field(default=None, max_length=150)

    @field_validator("title", "description", "category")
    @classmethod
    def clean_optional_text(cls, value):
        if value is None:
            return None

        return validate_text(value)

    @field_validator("locality")
    @classmethod
    def clean_optional_locality(cls, value):
        if value is None:
            return None

        return value.strip() or None

    @model_validator(mode="after")
    def validate_budget(self):
        minimum = self.budget_min_rupees
        maximum = self.budget_max_rupees

        if minimum is not None and maximum is not None:
            if minimum > maximum:
                raise ValueError("Minimum budget cannot exceed maximum budget.")

        return self


# =========================================
# UPDATE ADVERTISEMENT STATUS
# =========================================


class AdStatusUpdate(BaseModel):
    status: AdStatus


# =========================================
# ADVERTISEMENT RESPONSE
# =========================================


class AdResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str

    student_id: str

    title: str

    description: str

    category: str

    budget_min_paise: Optional[int] = None

    budget_max_paise: Optional[int] = None

    deadline: Optional[datetime] = None

    city: str

    locality: Optional[str] = None

    status: AdStatus

    views: int = 0

    created_at: datetime

    updated_at: datetime


# =========================================
# CREATE MONGODB ADVERTISEMENT DOCUMENT
# =========================================


def create_ad_document(data: AdCreate, user):
    now = datetime.now(timezone.utc)

    # Convert rupees into paise.
    minimum_paise = (
        data.budget_min_rupees * 100 if data.budget_min_rupees is not None else None
    )

    maximum_paise = (
        data.budget_max_rupees * 100 if data.budget_max_rupees is not None else None
    )

    # Support both Pydantic user objects and dictionaries.
    if isinstance(user, dict):
        student_id = user.get("id") or user.get("_id")
    else:
        student_id = getattr(user, "id", None)

        if student_id is None:
            student_id = getattr(user, "_id", None)

    if student_id is None:
        raise ValueError("Student ID is missing.")

    return {
        "student_id": str(student_id),
        "title": data.title,
        "description": data.description,
        "category": data.category,
        "budget_min_paise": minimum_paise,
        "budget_max_paise": maximum_paise,
        "deadline": data.deadline,
        "city": data.city,
        "locality": data.locality,
        "status": "open",
        "views": 0,
        "created_at": now,
        "updated_at": now,
        "deleted_at": None,
    }
