from datetime import datetime, timezone
from typing import Optional, Literal

from pydantic import (
    BaseModel,
    Field,
    ConfigDict,
    field_validator,
)


# =========================================
# CONVERSATION STATUS
# =========================================

ConversationStatus = Literal["active", "closed", "blocked"]


# =========================================
# MESSAGE STATUS
# =========================================

MessageType = Literal["text", "attachment", "offer"]


class MessageAttachment(BaseModel):
    filename: str
    content_type: str
    size: int


# =========================================
# CREATE CONVERSATION
# =========================================


class ConversationCreate(BaseModel):
    ad_id: str = Field(..., min_length=1, max_length=100)

    @field_validator("ad_id")
    @classmethod
    def validate_ad_id(cls, value):
        return value.strip()


# =========================================
# CREATE MESSAGE
# =========================================


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)

    message_type: MessageType = "text"

    @field_validator("content")
    @classmethod
    def validate_content(cls, value):
        value = value.strip()

        if not value:
            raise ValueError("Message cannot be empty.")

        return value


# =========================================
# CONVERSATION RESPONSE
# =========================================


class ConversationResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str

    ad_id: str

    student_id: str

    helper_id: str

    status: ConversationStatus

    last_message: Optional[str] = None

    last_message_at: Optional[datetime] = None

    created_at: datetime

    updated_at: datetime


# =========================================
# MESSAGE RESPONSE
# =========================================


class MessageResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str

    conversation_id: str

    sender_id: str

    message_type: MessageType

    content: str

    attachment: Optional[MessageAttachment] = None

    deal_id: Optional[str] = None

    created_at: datetime

    is_read: bool = False

    read_at: Optional[datetime] = None

    is_deleted: bool = False


# =========================================
# CREATE CONVERSATION DOCUMENT
# =========================================


def create_conversation_document(ad_id: str, student_id: str, helper_id: str):
    now = datetime.now(timezone.utc)

    return {
        "ad_id": str(ad_id),
        "student_id": str(student_id),
        "helper_id": str(helper_id),
        "status": "active",
        "last_message": None,
        "last_message_at": None,
        "created_at": now,
        "updated_at": now,
    }


# =========================================
# CREATE MESSAGE DOCUMENT
# =========================================


def create_message_document(
    conversation_id: str, sender_id: str, message: MessageCreate
):
    now = datetime.now(timezone.utc)

    return {
        "conversation_id": str(conversation_id),
        "sender_id": str(sender_id),
        "message_type": message.message_type,
        "content": message.content,
        "created_at": now,
        "is_read": False,
        "read_at": None,
        "is_deleted": False,
    }
