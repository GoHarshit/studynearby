from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from pymongo.errors import DuplicateKeyError

from app.db import get_db
from app.dependencies import get_current_user
from app.models.chat import create_conversation_document
from app.services.payout_access import (
    helper_can_chat,
    require_conversation_helper_submitted,
    require_helper_payout_submitted,
)


router = APIRouter(prefix="/conversations", tags=["Conversations"])


# =========================================
# SERIALIZE CONVERSATION
# =========================================


def serialize_conversation(conversation):
    result = dict(conversation)

    result["id"] = str(result.pop("_id"))

    return result


# =========================================
# GET CONVERSATION MEMBERSHIP
# =========================================


def get_member_conversation(conversation_id: str, user: dict, db):
    if not ObjectId.is_valid(conversation_id):
        raise HTTPException(status_code=400, detail="Invalid conversation ID")

    conversation = db.conversations.find_one(
        {
            "_id": ObjectId(conversation_id),
            "$or": [{"student_id": user["id"]}, {"helper_id": user["id"]}],
        }
    )

    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")

    require_conversation_helper_submitted(conversation, db)
    return conversation


# =========================================
# CREATE CONVERSATION
# =========================================


@router.post("", status_code=201)
def create_conversation(ad_id: str, user=Depends(get_current_user), db=Depends(get_db)):
    if user["role"] != "helper":
        raise HTTPException(
            status_code=403, detail="Only helpers can start conversations"
        )
    require_helper_payout_submitted(user, db)

    if not ObjectId.is_valid(ad_id):
        raise HTTPException(status_code=400, detail="Invalid advertisement ID")

    ad = db.assignment_ads.find_one({"_id": ObjectId(ad_id), "status": "open"})

    if not ad:
        raise HTTPException(status_code=404, detail="Open advertisement not found")

    if ad["student_id"] == user["id"]:
        raise HTTPException(status_code=400, detail="You cannot contact yourself")

    if ad["city"].strip().lower() != user["city"].strip().lower():
        raise HTTPException(
            status_code=403, detail="Advertisement is outside your city"
        )

    # Check if conversation already exists.
    existing = db.conversations.find_one(
        {"ad_id": ad_id, "student_id": ad["student_id"], "helper_id": user["id"]}
    )

    if existing:
        return {**serialize_conversation(existing), "already_exists": True}

    conversation = create_conversation_document(
        ad_id=ad_id, student_id=ad["student_id"], helper_id=user["id"]
    )

    conversation["_id"] = ObjectId()

    try:
        db.conversations.insert_one(conversation)

    except DuplicateKeyError:
        existing = db.conversations.find_one(
            {"ad_id": ad_id, "student_id": ad["student_id"], "helper_id": user["id"]}
        )

        if existing:
            return {**serialize_conversation(existing), "already_exists": True}

        raise

    return {**serialize_conversation(conversation), "already_exists": False}


# =========================================
# LIST MY CONVERSATIONS
# =========================================


@router.get("")
def list_conversations(user=Depends(get_current_user), db=Depends(get_db)):
    require_helper_payout_submitted(user, db)
    query = {"$or": [{"student_id": user["id"]}, {"helper_id": user["id"]}]}

    cursor = db.conversations.find(query).sort("last_message_at", -1).limit(100)
    conversations = list(cursor)
    if user["role"] == "student":
        conversations = [
            conversation
            for conversation in conversations
            if helper_can_chat(conversation["helper_id"], db)
        ]
    conversation_ids = [str(conversation["_id"]) for conversation in conversations]
    unread_counts = {}
    unread_messages = db.messages.find(
        {
            "conversation_id": {"$in": conversation_ids},
            "sender_id": {"$ne": user["id"]},
            "is_read": False,
            "is_deleted": False,
        },
        {"conversation_id": 1, "_id": 0},
    )
    for message in unread_messages:
        message_conversation_id = str(message["conversation_id"])
        unread_counts[message_conversation_id] = (
            unread_counts.get(message_conversation_id, 0) + 1
        )

    result = []

    for conversation in conversations:
        item = serialize_conversation(conversation)
        item["unread_count"] = unread_counts.get(item["id"], 0)

        ad = (
            db.assignment_ads.find_one({"_id": ObjectId(conversation["ad_id"])})
            if ObjectId.is_valid(conversation["ad_id"])
            else None
        )

        other_user_id = (
            conversation["helper_id"]
            if conversation["student_id"] == user["id"]
            else conversation["student_id"]
        )

        other_user = (
            db.users.find_one({"_id": ObjectId(other_user_id)}, {"full_name": 1})
            if ObjectId.is_valid(other_user_id)
            else None
        )

        item["ad_title"] = ad["title"] if ad else "Advertisement"

        item["other_user_name"] = other_user["full_name"] if other_user else "User"

        result.append(item)

    return result


@router.get("/unread-count")
def get_unread_message_count(user=Depends(get_current_user), db=Depends(get_db)):
    if user["role"] == "helper" and not helper_can_chat(user["id"], db):
        return {"unread_count": 0}

    conversations = db.conversations.find(
        {"$or": [{"student_id": user["id"]}, {"helper_id": user["id"]}]},
        {"_id": 1},
    )
    conversation_ids = []
    for conversation in conversations:
        if user["role"] == "student" and not helper_can_chat(
            conversation["helper_id"], db
        ):
            continue
        conversation_ids.append(str(conversation["_id"]))

    if not conversation_ids:
        return {"unread_count": 0}

    unread_count = db.messages.count_documents(
        {
            "conversation_id": {"$in": conversation_ids},
            "sender_id": {"$ne": user["id"]},
            "is_read": False,
            "is_deleted": False,
        }
    )

    return {"unread_count": unread_count}


# =========================================
# GET SINGLE CONVERSATION
# =========================================


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: str, user=Depends(get_current_user), db=Depends(get_db)
):
    conversation = get_member_conversation(conversation_id, user, db)

    return serialize_conversation(conversation)


# =========================================
# CLOSE CONVERSATION
# =========================================


@router.patch("/{conversation_id}/close")
def close_conversation(
    conversation_id: str, user=Depends(get_current_user), db=Depends(get_db)
):
    conversation = get_member_conversation(conversation_id, user, db)

    if conversation["status"] != "active":
        raise HTTPException(status_code=409, detail="Conversation is not active")

    db.conversations.update_one(
        {"_id": conversation["_id"], "status": "active"},
        {"$set": {"status": "closed", "updated_at": datetime.now(timezone.utc)}},
    )

    return {"message": "Conversation closed successfully"}
