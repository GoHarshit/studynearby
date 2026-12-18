from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.db import get_db
from app.security import decode_access_token

from app.services.websocket_manager import manager
from app.services.moderations import moderate_message
from app.services.notifications import create_notification
from app.services.payout_access import helper_can_chat

from fastapi import Depends, HTTPException

from app.dependencies import get_current_user

from app.core.config import settings


router = APIRouter(tags=["Real-time Chat"])


# =========================================
# GET USER FROM WEBSOCKET TOKEN
# =========================================


def get_websocket_user(token: str, db):
    subject = decode_access_token(token)

    if not subject or not ObjectId.is_valid(subject):
        return None

    user = db.users.find_one({"_id": ObjectId(subject), "is_active": True})

    if not user:
        return None

    user["id"] = str(user.pop("_id"))

    return user


# =========================================
# GET CONVERSATION FOR MEMBER
# =========================================


def get_chat_conversation(conversation_id: str, user_id: str, db):
    if not ObjectId.is_valid(conversation_id):
        return None

    conversation = db.conversations.find_one(
        {
            "_id": ObjectId(conversation_id),
            "status": "active",
            "$or": [{"student_id": user_id}, {"helper_id": user_id}],
        }
    )
    if conversation and not helper_can_chat(conversation["helper_id"], db):
        return None
    return conversation


# =========================================
# WEBSOCKET CHAT
# =========================================


@router.websocket("/ws/chat/{conversation_id}")
async def websocket_chat(websocket: WebSocket, conversation_id: str):
    db = get_db()

    # Browser can send an HttpOnly cookie.
    token = websocket.cookies.get("access_token")

    # Temporary compatibility with clients using query tokens.
    if not token:
        token = websocket.query_params.get("token")

    if not token:
        await websocket.close(code=1008)
        return

    user = get_websocket_user(token, db)

    if not user:
        await websocket.close(code=1008)
        return

    conversation = get_chat_conversation(conversation_id, user["id"], db)

    if not conversation:
        await websocket.close(code=1008)
        return

    # Connect the authenticated user.
    await manager.connect(conversation_id, websocket, user["id"])

    other_user_id = (
        conversation["helper_id"]
        if conversation["student_id"] == user["id"]
        else conversation["student_id"]
    )

    try:
        while True:
            data = await websocket.receive_json()

            if not helper_can_chat(conversation["helper_id"], db):
                await websocket.close(code=1008)
                manager.disconnect(conversation_id, websocket, user["id"])
                return

            if not isinstance(data, dict):
                await websocket.send_json(
                    {"type": "error", "message": "Invalid message format"}
                )

                continue

            if data.get("type") != "text":
                await websocket.send_json(
                    {"type": "error", "message": "Unsupported message type"}
                )

                continue

            content = data.get("content", "")

            if not isinstance(content, str):
                continue

            content = content.strip()

            if not content or len(content) > 2000:
                await websocket.send_json(
                    {
                        "type": "error",
                        "message": "Message must contain 1-2000 characters",
                    }
                )

                continue

            # Check contact-sharing restrictions.
            moderation = moderate_message(content)

            if not moderation["allowed"]:
                db.moderation_logs.insert_one(
                    {
                        "user_id": user["id"],
                        "conversation_id": conversation_id,
                        "violations": moderation["violations"],
                        "created_at": datetime.now(timezone.utc),
                    }
                )

                await websocket.send_json(
                    {
                        "type": "moderation_error",
                        "message": moderation["message"],
                        "violations": moderation["violations"],
                    }
                )

                continue

            now = datetime.now(timezone.utc)

            # Save message in MongoDB.
            message = {
                "conversation_id": conversation_id,
                "sender_id": user["id"],
                "message_type": "text",
                "content": content,
                "created_at": now,
                "is_read": False,
                "read_at": None,
                "is_deleted": False,
            }

            result = db.messages.insert_one(message)

            outgoing = {
                "type": "chat_message",
                "id": str(result.inserted_id),
                "conversation_id": conversation_id,
                "sender_id": user["id"],
                "content": content,
                "message_type": "text",
                "created_at": now.isoformat(),
                "is_read": False,
            }

            # Update conversation preview.
            db.conversations.update_one(
                {"_id": conversation["_id"], "status": "active"},
                {
                    "$set": {
                        "last_message": content[:200],
                        "last_message_at": now,
                        "updated_at": now,
                    }
                },
            )

            # Send message to both participants.
            await manager.broadcast(conversation_id, outgoing)

            # Save persistent notification.
            notification = create_notification(
                db=db,
                user_id=other_user_id,
                title="New Message",
                message=f"You received a message from {user['full_name']}.",
                notification_type="new_message",
                data={"conversation_id": conversation_id},
            )

            # Deliver notification to active user connections.
            await manager.send_to_user(other_user_id, notification)

    except WebSocketDisconnect:
        manager.disconnect(conversation_id, websocket, user["id"])

    except Exception:
        manager.disconnect(conversation_id, websocket, user["id"])

        try:
            await websocket.close(code=1011)

        except Exception:
            pass


# =========================================
# GET CHAT HISTORY
# =========================================


@router.get("/conversations/{conversation_id}/messages")
def get_chat_history(
    conversation_id: str, page: int = 1, user=Depends(get_current_user)
):
    db = get_db()

    conversation = get_chat_conversation(conversation_id, user["id"], db)

    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")

    page = max(page, 1)

    cursor = (
        db.messages.find({"conversation_id": conversation_id, "is_deleted": False})
        .sort("created_at", -1)
        .skip((page - 1) * 50)
        .limit(50)
    )

    messages = []

    for message in cursor:
        message["id"] = str(message.pop("_id"))
        message.pop("storage_key", None)

        messages.append(message)

    # Return messages in chronological order.
    messages.reverse()

    return {"conversation_id": conversation_id, "messages": messages, "page": page}


# =========================================
# MARK MESSAGES AS READ
# =========================================


@router.patch("/conversations/{conversation_id}/read")
def mark_messages_read(conversation_id: str, user=Depends(get_current_user)):
    db = get_db()

    conversation = get_chat_conversation(conversation_id, user["id"], db)

    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")

    now = datetime.now(timezone.utc)

    result = db.messages.update_many(
        {
            "conversation_id": conversation_id,
            "sender_id": {"$ne": user["id"]},
            "is_read": False,
        },
        {"$set": {"is_read": True, "read_at": now}},
    )

    return {
        "message": "Messages marked as read",
        "updated_count": result.modified_count,
    }
