from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.db import get_db
from app.dependencies import get_current_user
from app.services.notifications import create_notification
from app.services.payout_access import require_conversation_helper_submitted
from app.services.storage import (
    get_private_file_path,
    upload_private_file,
    validate_private_upload,
)
from app.services.websocket_manager import manager

router = APIRouter(tags=["Attachments"])

def validate_upload(file: UploadFile):
    return validate_private_upload(file)


@router.post("/ads/{ad_id}/attachments")
def upload_attachment(
    ad_id: str,
    file: UploadFile = File(...),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    # Validate ad ID
    if not ObjectId.is_valid(ad_id):
        raise HTTPException(status_code=400, detail="Invalid ad ID")

    # Find the advertisement
    user_id = user["id"]
    ad = db.assignment_ads.find_one({"_id": ObjectId(ad_id), "student_id": user_id})

    if not ad:
        raise HTTPException(status_code=404, detail="Ad not found")

    if ad.get("status") != "open":
        raise HTTPException(status_code=400, detail="This ad is not accepting changes")

    file_size = validate_upload(file)

    storage_file = upload_private_file(file, user_id)

    attachment = {
        "ad_id": ObjectId(ad_id),
        "owner_id": user_id,
        "filename": storage_file["original_name"],
        "storage_key": storage_file["storage_path"],
        "content_type": file.content_type,
        "size": file_size,
        "created_at": datetime.now(timezone.utc),
    }

    result = db.ad_attachments.insert_one(attachment)

    return {
        "id": str(result.inserted_id),
        "filename": storage_file["original_name"],
        "message": "Document uploaded successfully",
    }


@router.get("/ads/{ad_id}/attachments/{attachment_id}")
def download_ad_attachment(
    ad_id: str,
    attachment_id: str,
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    if not ObjectId.is_valid(ad_id) or not ObjectId.is_valid(attachment_id):
        raise HTTPException(status_code=404, detail="Attachment not found")

    ad = db.assignment_ads.find_one({"_id": ObjectId(ad_id)})

    if not ad:
        raise HTTPException(status_code=404, detail="Attachment not found")

    is_owner = ad["student_id"] == user["id"]
    if (
        user["role"] == "helper"
        and user["city"].strip().lower() != ad["city"].strip().lower()
    ):
        raise HTTPException(
            status_code=403, detail="Advertisement is not available in your city"
        )
    if ad["status"] == "closed" and not is_owner:
        raise HTTPException(status_code=404, detail="Attachment not found")

    attachment = db.ad_attachments.find_one(
        {"_id": ObjectId(attachment_id), "ad_id": ObjectId(ad_id)}
    )

    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found")

    path = get_private_file_path(attachment["storage_key"])
    content_disposition = (
        "inline" if attachment["content_type"].startswith("image/") else "attachment"
    )

    return FileResponse(
        path,
        media_type=attachment["content_type"],
        filename=attachment["filename"],
        content_disposition_type=content_disposition,
    )


@router.post("/conversations/{conversation_id}/attachments", status_code=201)
async def upload_chat_attachment(
    conversation_id: str,
    file: UploadFile = File(...),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    if not ObjectId.is_valid(conversation_id):
        raise HTTPException(status_code=400, detail="Invalid conversation ID")

    conversation = db.conversations.find_one(
        {
            "_id": ObjectId(conversation_id),
            "status": "active",
            "$or": [{"student_id": user["id"]}, {"helper_id": user["id"]}],
        }
    )

    if not conversation:
        raise HTTPException(status_code=404, detail="Active conversation not found")

    require_conversation_helper_submitted(conversation, db)

    file_size = validate_upload(file)
    storage_file = upload_private_file(file, user["id"])
    now = datetime.now(timezone.utc)
    filename = storage_file["original_name"]
    message = {
        "conversation_id": conversation_id,
        "sender_id": user["id"],
        "message_type": "attachment",
        "content": filename,
        "storage_key": storage_file["storage_path"],
        "attachment": {
            "filename": filename,
            "content_type": file.content_type,
            "size": file_size,
        },
        "created_at": now,
        "is_read": False,
        "read_at": None,
        "is_deleted": False,
    }
    result = db.messages.insert_one(message)

    db.conversations.update_one(
        {"_id": conversation["_id"], "status": "active"},
        {
            "$set": {
                "last_message": f"Attachment: {filename}"[:200],
                "last_message_at": now,
                "updated_at": now,
            }
        },
    )

    outgoing = {
        "type": "chat_message",
        "id": str(result.inserted_id),
        "conversation_id": conversation_id,
        "sender_id": user["id"],
        "message_type": "attachment",
        "content": filename,
        "attachment": message["attachment"],
        "created_at": now.isoformat(),
        "is_read": False,
    }
    await manager.broadcast(conversation_id, outgoing)

    other_user_id = (
        conversation["helper_id"]
        if conversation["student_id"] == user["id"]
        else conversation["student_id"]
    )
    notification = create_notification(
        db=db,
        user_id=other_user_id,
        title="New Message",
        message=f"{user.get('full_name', 'A participant')} shared a file.",
        notification_type="new_message",
        data={"conversation_id": conversation_id},
    )
    await manager.send_to_user(other_user_id, notification)

    return outgoing


@router.get("/conversations/{conversation_id}/messages/{message_id}/attachment")
def download_chat_attachment(
    conversation_id: str,
    message_id: str,
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    if not ObjectId.is_valid(conversation_id) or not ObjectId.is_valid(message_id):
        raise HTTPException(status_code=404, detail="Attachment not found")

    conversation = db.conversations.find_one(
        {
            "_id": ObjectId(conversation_id),
            "status": "active",
            "$or": [{"student_id": user["id"]}, {"helper_id": user["id"]}],
        }
    )

    if not conversation:
        raise HTTPException(status_code=404, detail="Attachment not found")

    require_conversation_helper_submitted(conversation, db)

    message = db.messages.find_one(
        {
            "_id": ObjectId(message_id),
            "conversation_id": conversation_id,
            "message_type": "attachment",
            "is_deleted": False,
        }
    )

    if not message:
        raise HTTPException(status_code=404, detail="Attachment not found")

    path = get_private_file_path(message["storage_key"])
    content_type = message["attachment"]["content_type"]
    content_disposition = (
        "inline" if content_type.startswith("image/") else "attachment"
    )

    return FileResponse(
        path,
        media_type=content_type,
        filename=message["attachment"]["filename"],
        content_disposition_type=content_disposition,
    )
