import re
import secrets
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.db import get_db
from app.dependencies import get_support_admin
from app.models.admin import (
    AdminUserStatusUpdate,
    AdminUserUpdate,
    SupportTicketStatusUpdate,
)
from app.routers.support import get_ticket_or_404, serialize_ticket
from app.security import hash_password
from app.services.order_disputes import sync_order_dispute_with_ticket
from app.services.support_mail import send_support_email

router = APIRouter(
    prefix="/admin",
    tags=["Admin portal"],
    dependencies=[Depends(get_support_admin)],
)


def get_object_id(value: str, label: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise HTTPException(status_code=400, detail=f"Invalid {label} ID")
    return ObjectId(value)


def ensure_managed_user(user: dict):
    if user.get("anonymized_at"):
        raise HTTPException(
            status_code=409, detail="Anonymized accounts cannot be changed"
        )
    if (
        user.get("is_support_admin")
        or user["email"].lower() in settings.support_admin_email_list
    ):
        raise HTTPException(
            status_code=403, detail="Admin accounts cannot be modified here"
        )


def record_admin_action(
    db, admin_id: str, action: str, target_type: str, target_id: str
):
    db.admin_audit_log.insert_one(
        {
            "admin_id": admin_id,
            "action": action,
            "target_type": target_type,
            "target_id": target_id,
            "created_at": datetime.now(timezone.utc),
        }
    )


def admin_user_response(user: dict, profile: dict | None = None) -> dict:
    is_anonymized = bool(user.get("anonymized_at"))
    return {
        "id": str(user["_id"]),
        "full_name": user["full_name"],
        "email": None if is_anonymized else user["email"],
        "role": user["role"],
        "city": user["city"],
        "locality": user.get("locality"),
        "is_active": user.get("is_active", True),
        "is_anonymized": is_anonymized,
        "created_at": user.get("created_at"),
        "bio": profile.get("bio") if profile else None,
        "skills": profile.get("skills") if profile else None,
        "hourly_rate": profile.get("hourly_rate") if profile else None,
    }


@router.get("/support/tickets")
def list_admin_tickets(
    status: str | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    db=Depends(get_db),
):
    filters = {}
    if status:
        if status not in {"open", "in_progress", "resolved"}:
            raise HTTPException(status_code=400, detail="Invalid ticket status")
        filters["status"] = status
    if search and search.strip():
        pattern = re.escape(search.strip())
        filters["$or"] = [
            {"subject": {"$regex": pattern, "$options": "i"}},
            {"description": {"$regex": pattern, "$options": "i"}},
            {"user_id": {"$regex": pattern, "$options": "i"}},
        ]

    cursor = (
        db.support_tickets.find(filters)
        .sort("updated_at", -1)
        .skip((page - 1) * 50)
        .limit(50)
    )
    tickets = []
    for ticket in cursor:
        requester = None
        if ObjectId.is_valid(ticket["user_id"]):
            requester = db.users.find_one({"_id": ObjectId(ticket["user_id"])})
        serialized = serialize_ticket(ticket, include_requester=True)
        serialized["requester"] = (
            {
                "id": ticket["user_id"],
                "name": requester["full_name"],
                "email": requester["email"],
                "role": ticket["user_role"],
            }
            if requester
            else {
                "id": ticket["user_id"],
                "name": "Deleted user",
                "email": None,
                "role": ticket["user_role"],
            }
        )
        tickets.append(serialized)
    return {
        "items": tickets,
        "page": page,
        "page_size": 50,
        "total": db.support_tickets.count_documents(filters),
    }


@router.get("/support/tickets/{ticket_id}")
def get_admin_ticket(
    ticket_id: str,
    db=Depends(get_db),
):
    ticket = get_ticket_or_404(ticket_id, db)
    response = serialize_ticket(ticket, include_requester=True)
    requester = None
    if ObjectId.is_valid(ticket["user_id"]):
        requester = db.users.find_one({"_id": ObjectId(ticket["user_id"])})
    response["requester"] = (
        {
            "id": ticket["user_id"],
            "name": requester["full_name"],
            "email": requester["email"],
            "role": ticket["user_role"],
        }
        if requester
        else {
            "id": ticket["user_id"],
            "name": "Deleted user",
            "email": None,
            "role": ticket["user_role"],
        }
    )
    return response


@router.patch("/support/tickets/{ticket_id}")
def update_admin_ticket(
    ticket_id: str,
    payload: SupportTicketStatusUpdate,
    admin=Depends(get_support_admin),
    db=Depends(get_db),
):
    ticket = get_ticket_or_404(ticket_id, db)
    status_changed = payload.status != ticket["status"]
    now = datetime.now(timezone.utc)
    if payload.status != "resolved":
        sync_order_dispute_with_ticket(db, ticket, payload.status, admin["id"])
    db.support_tickets.update_one(
        {"_id": ticket["_id"]},
        {
            "$set": {
                "status": payload.status,
                "updated_at": now,
                "status_updated_by": admin["id"],
            }
        },
    )
    if payload.status == "resolved":
        sync_order_dispute_with_ticket(db, ticket, payload.status, admin["id"])
    record_admin_action(db, admin["id"], "ticket_status_updated", "ticket", ticket_id)

    requester = None
    if ObjectId.is_valid(ticket["user_id"]):
        requester = db.users.find_one({"_id": ObjectId(ticket["user_id"])})
    if requester and status_changed:
        notification_status = send_support_email(
            [requester["email"]],
            f"StudyNearby support request status: {payload.status.replace('_', ' ')}",
            (
                f"Your request \"{ticket['subject']}\" is now "
                f"{payload.status.replace('_', ' ')}.\n\n"
                "Sign in to StudyNearby and open Support to view the case."
            ),
        )
        db.support_tickets.update_one(
            {"_id": ticket["_id"]},
            {"$set": {"notification_status": notification_status}},
        )
    updated = get_ticket_or_404(ticket_id, db)
    response = serialize_ticket(updated, include_requester=True)
    response["requester"] = (
        {
            "id": ticket["user_id"],
            "name": requester["full_name"],
            "email": requester["email"],
            "role": ticket["user_role"],
        }
        if requester
        else {
            "id": ticket["user_id"],
            "name": "Deleted user",
            "email": None,
            "role": ticket["user_role"],
        }
    )
    return response


@router.get("/users")
def list_admin_users(
    search: str | None = None,
    role: str | None = None,
    page: int = Query(default=1, ge=1),
    db=Depends(get_db),
):
    filters = {
        "email": {"$nin": settings.support_admin_email_list},
        "role": {"$in": ["student", "helper"]},
    }
    if role:
        if role not in {"student", "helper"}:
            raise HTTPException(status_code=400, detail="Invalid account role")
        filters["role"] = role
    if search and search.strip():
        pattern = re.escape(search.strip())
        filters["$or"] = [
            {"full_name": {"$regex": pattern, "$options": "i"}},
            {"email": {"$regex": pattern, "$options": "i"}},
            {"city": {"$regex": pattern, "$options": "i"}},
        ]

    users = []
    cursor = (
        db.users.find(filters, {"password_hash": 0})
        .sort("created_at", -1)
        .skip((page - 1) * 50)
        .limit(50)
    )
    for user in cursor:
        profile = db.profiles.find_one({"user_id": str(user["_id"])})
        users.append(admin_user_response(user, profile))
    return {
        "items": users,
        "page": page,
        "page_size": 50,
        "total": db.users.count_documents(filters),
    }


@router.patch("/users/{user_id}")
def update_admin_user(
    user_id: str,
    payload: AdminUserUpdate,
    admin=Depends(get_support_admin),
    db=Depends(get_db),
):
    user_object_id = get_object_id(user_id, "user")
    user = db.users.find_one({"_id": user_object_id})
    if not user:
        raise HTTPException(status_code=404, detail="Account not found")
    ensure_managed_user(user)

    updates = payload.model_dump(exclude_unset=True)
    profile_updates = {
        key: updates.pop(key)
        for key in ("bio", "skills", "hourly_rate")
        if key in updates
    }
    if "email" in updates:
        if updates["email"] is None:
            raise HTTPException(status_code=400, detail="Email cannot be blank")
        updates["email"] = str(updates["email"]).lower()
        if updates["email"] in settings.support_admin_email_list:
            raise HTTPException(
                status_code=409,
                detail="An allowlisted admin email cannot be assigned to this account",
            )
    if updates:
        updates["updated_at"] = datetime.now(timezone.utc)
        try:
            db.users.update_one({"_id": user_object_id}, {"$set": updates})
        except DuplicateKeyError as error:
            raise HTTPException(
                status_code=409, detail="Email is already in use"
            ) from error
    if profile_updates:
        db.profiles.update_one(
            {"user_id": user_id}, {"$set": profile_updates}, upsert=True
        )

    record_admin_action(db, admin["id"], "user_profile_updated", "user", user_id)
    updated_user = db.users.find_one({"_id": user_object_id})
    updated_profile = db.profiles.find_one({"user_id": user_id})
    return admin_user_response(updated_user, updated_profile)


@router.patch("/users/{user_id}/status")
def update_admin_user_status(
    user_id: str,
    payload: AdminUserStatusUpdate,
    admin=Depends(get_support_admin),
    db=Depends(get_db),
):
    user_object_id = get_object_id(user_id, "user")
    user = db.users.find_one({"_id": user_object_id})
    if not user:
        raise HTTPException(status_code=404, detail="Account not found")
    ensure_managed_user(user)

    db.users.update_one(
        {"_id": user_object_id},
        {
            "$set": {
                "is_active": payload.is_active,
                "updated_at": datetime.now(timezone.utc),
                "status_updated_by": admin["id"],
            }
        },
    )
    record_admin_action(
        db,
        admin["id"],
        "user_reactivated" if payload.is_active else "user_suspended",
        "user",
        user_id,
    )
    user["is_active"] = payload.is_active
    return admin_user_response(user, db.profiles.find_one({"user_id": user_id}))


@router.delete("/users/{user_id}")
def anonymize_admin_user(
    user_id: str,
    admin=Depends(get_support_admin),
    db=Depends(get_db),
):
    user_object_id = get_object_id(user_id, "user")
    user = db.users.find_one({"_id": user_object_id})
    if not user:
        raise HTTPException(status_code=404, detail="Account not found")
    ensure_managed_user(user)

    active_orders = db.marketplace_orders.count_documents(
        {
            "$or": [{"student_id": user_id}, {"helper_id": user_id}],
            "status": {
                "$in": [
                    "awaiting_payment",
                    "paid",
                    "in_progress",
                    "submitted",
                    "delivered",
                ]
            },
        }
    )
    if active_orders:
        raise HTTPException(
            status_code=409,
            detail="Resolve active orders before anonymizing this account",
        )

    now = datetime.now(timezone.utc)
    replacement_email = f"deleted+{user_id}@accounts.studynearby.invalid"
    db.users.update_one(
        {"_id": user_object_id},
        {
            "$set": {
                "full_name": "Deleted user",
                "email": replacement_email,
                "password_hash": hash_password(secrets.token_urlsafe(32)),
                "city": "Unavailable",
                "locality": None,
                "is_active": False,
                "anonymized_at": now,
                "anonymized_by": admin["id"],
            }
        },
    )
    db.profiles.update_one(
        {"user_id": user_id},
        {"$set": {"bio": None, "skills": None, "hourly_rate": None}},
    )
    db.support_tickets.update_many(
        {"user_id": user_id, "messages.0": {"$exists": True}},
        {
            "$set": {
                "messages.$[message].sender_name": "Deleted user",
            }
        },
        array_filters=[
            {
                "message.sender_id": user_id,
                "message.sender_role": {"$in": ["student", "helper"]},
            }
        ],
    )
    db.assignment_ads.update_many(
        {"student_id": user_id, "status": "open"},
        {
            "$set": {
                "status": "paused",
                "admin_paused": True,
                "updated_at": now,
            }
        },
    )
    record_admin_action(db, admin["id"], "user_anonymized", "user", user_id)
    return {"id": user_id, "status": "anonymized"}


@router.get("/ads")
def list_admin_ads(
    search: str | None = None,
    status: str | None = None,
    page: int = Query(default=1, ge=1),
    db=Depends(get_db),
):
    filters = {}
    if status:
        if status not in {"open", "paused", "closed"}:
            raise HTTPException(status_code=400, detail="Invalid advertisement status")
        filters["status"] = status
    if search and search.strip():
        pattern = re.escape(search.strip())
        filters["$or"] = [
            {"title": {"$regex": pattern, "$options": "i"}},
            {"description": {"$regex": pattern, "$options": "i"}},
            {"city": {"$regex": pattern, "$options": "i"}},
            {"student_id": {"$regex": pattern, "$options": "i"}},
        ]

    ads = []
    cursor = (
        db.assignment_ads.find(filters)
        .sort("created_at", -1)
        .skip((page - 1) * 50)
        .limit(50)
    )
    for ad in cursor:
        owner = None
        if ObjectId.is_valid(ad["student_id"]):
            owner = db.users.find_one(
                {"_id": ObjectId(ad["student_id"])}, {"full_name": 1, "email": 1}
            )
        ads.append(
            {
                "id": str(ad["_id"]),
                "title": ad["title"],
                "description": ad["description"],
                "category": ad["category"],
                "city": ad["city"],
                "locality": ad.get("locality"),
                "status": ad["status"],
                "budget_min_paise": ad.get("budget_min_paise"),
                "budget_max_paise": ad.get("budget_max_paise"),
                "created_at": ad.get("created_at"),
                "owner": (
                    {
                        "name": owner["full_name"],
                        "email": owner["email"],
                    }
                    if owner and owner.get("is_active", True)
                    else {"name": "Deleted user", "email": None}
                ),
            }
        )
    return {
        "items": ads,
        "page": page,
        "page_size": 50,
        "total": db.assignment_ads.count_documents(filters),
    }
