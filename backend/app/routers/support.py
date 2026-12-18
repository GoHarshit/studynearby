from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.core.config import settings
from app.db import get_db
from app.dependencies import get_current_user
from app.models.admin import SupportTicketMessageCreate
from app.models.support import SupportTicketCreate
from app.services.order_disputes import open_order_dispute
from app.services.support_mail import send_support_email

router = APIRouter(prefix="/support", tags=["Support"])


def get_ticket_or_404(ticket_id: str, db):
    if not ObjectId.is_valid(ticket_id):
        raise HTTPException(status_code=400, detail="Invalid support ticket ID")
    ticket = db.support_tickets.find_one({"_id": ObjectId(ticket_id)})
    if not ticket:
        raise HTTPException(status_code=404, detail="Support request not found")
    return ticket


def serialize_ticket(ticket: dict, include_requester: bool = False) -> dict:
    messages = [
        {
            "sender_role": message["sender_role"],
            "sender_name": message["sender_name"],
            "body": message["body"],
            "created_at": message["created_at"],
        }
        for message in ticket.get("messages", [])
    ]
    result = {
        "id": str(ticket["_id"]),
        "category": ticket["category"],
        "subject": ticket["subject"],
        "description": ticket["description"],
        "deal_id": str(ticket["deal_id"]) if ticket.get("deal_id") else None,
        "status": ticket["status"],
        "created_at": ticket["created_at"],
        "updated_at": ticket["updated_at"],
        "messages": messages,
        "notification_status": ticket.get("notification_status"),
    }
    if include_requester:
        result["requester"] = ticket.get("requester", {})
    return result


@router.post("/tickets", status_code=201)
def create_support_ticket(
    payload: SupportTicketCreate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    deal_id = None
    dispute_order = None
    if payload.deal_id:
        if not ObjectId.is_valid(payload.deal_id):
            raise HTTPException(status_code=400, detail="Invalid deal ID")

        deal = db.deals.find_one(
            {
                "_id": ObjectId(payload.deal_id),
                "$or": [{"sender_id": user["id"]}, {"receiver_id": user["id"]}],
            }
        )
        if not deal:
            raise HTTPException(status_code=404, detail="Deal not found")
        deal_id = str(deal["_id"])
        if payload.category == "dispute":
            if user["role"] != "student":
                raise HTTPException(
                    status_code=403, detail="Only students can open payout disputes."
                )
            dispute_order = db.marketplace_orders.find_one(
                {"deal_id": deal_id, "student_id": user["id"]}
            )
            if not dispute_order:
                raise HTTPException(
                    status_code=404, detail="Paid order for this deal was not found."
                )

    if payload.category == "dispute" and not deal_id:
        raise HTTPException(
            status_code=400, detail="A dispute must be linked to a deal."
        )

    now = datetime.now(timezone.utc)
    ticket_id = ObjectId()
    ticket = {
        "_id": ticket_id,
        "user_id": user["id"],
        "user_role": user["role"],
        "category": payload.category,
        "subject": payload.subject,
        "description": payload.description,
        "deal_id": deal_id,
        "status": "open",
        "created_at": now,
        "updated_at": now,
        "messages": [
            {
                "sender_id": user["id"],
                "sender_role": user["role"],
                "sender_name": user["full_name"],
                "body": payload.description,
                "created_at": now,
            }
        ],
    }
    if dispute_order:
        open_order_dispute(db, dispute_order, user["id"], str(ticket_id))
    try:
        result = db.support_tickets.insert_one(ticket)
    except Exception:
        if dispute_order:
            db.marketplace_orders.update_one(
                {
                    "_id": dispute_order["_id"],
                    "dispute_ticket_id": str(ticket_id),
                },
                {
                    "$unset": {
                        "dispute_status": "",
                        "dispute_ticket_id": "",
                        "dispute_opened_at": "",
                    }
                },
            )
        raise
    ticket["_id"] = result.inserted_id

    ticket_url = f"{settings.frontend_origins.split(',')[0].rstrip('/')}/admin?ticket={result.inserted_id}"
    notification_status = send_support_email(
        settings.support_admin_email_list,
        f"New StudyNearby support request: {payload.subject}",
        (
            f"New request from {user['full_name']} ({user['role']}).\n\n"
            f"Category: {payload.category}\n"
            f"Reference: {result.inserted_id}\n"
            f"Description:\n{payload.description}\n\n"
            f"Admin portal: {ticket_url}"
        ),
    )
    db.support_tickets.update_one(
        {"_id": result.inserted_id},
        {"$set": {"notification_status": notification_status}},
    )
    ticket["notification_status"] = notification_status
    return serialize_ticket(ticket)


@router.get("/tickets")
def list_support_tickets(user=Depends(get_current_user), db=Depends(get_db)):
    tickets = (
        db.support_tickets.find({"user_id": user["id"]})
        .sort("updated_at", -1)
        .limit(100)
    )
    return [serialize_ticket(ticket) for ticket in tickets]


@router.get("/tickets/{ticket_id}")
def get_support_ticket(
    ticket_id: str, user=Depends(get_current_user), db=Depends(get_db)
):
    ticket = get_ticket_or_404(ticket_id, db)
    if ticket["user_id"] != user["id"] and not user.get("is_support_admin"):
        raise HTTPException(status_code=404, detail="Support request not found")
    return serialize_ticket(ticket, include_requester=user.get("is_support_admin"))


@router.post("/tickets/{ticket_id}/messages")
def create_support_message(
    ticket_id: str,
    payload: SupportTicketMessageCreate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    ticket = get_ticket_or_404(ticket_id, db)
    is_admin = user.get("is_support_admin", False)
    if ticket["user_id"] != user["id"] and not is_admin:
        raise HTTPException(status_code=404, detail="Support request not found")
    if ticket["status"] == "resolved":
        raise HTTPException(
            status_code=409,
            detail="This support request is resolved. Contact support to reopen it.",
        )

    now = datetime.now(timezone.utc)
    sender_role = "support" if is_admin else user["role"]
    message = {
        "sender_id": user["id"],
        "sender_role": sender_role,
        "sender_name": "Support team" if is_admin else user["full_name"],
        "body": payload.body,
        "created_at": now,
    }

    if is_admin:
        recipient = db.users.find_one({"_id": ObjectId(ticket["user_id"])})
        recipients = [recipient["email"]] if recipient else []
        recipient_name = recipient.get("full_name", "there") if recipient else "there"
        subject = f"Update on your StudyNearby request: {ticket['subject']}"
        body = (
            f"Hello {recipient_name},\n\n"
            f"Support replied to your request ({ticket_id}):\n\n"
            f"{payload.body}\n\n"
            "Sign in to StudyNearby and open Support to continue the conversation."
        )
    else:
        recipients = settings.support_admin_email_list
        subject = f"New reply on StudyNearby request: {ticket['subject']}"
        body = (
            f"{user['full_name']} replied to support request {ticket_id}:\n\n"
            f"{payload.body}\n"
            f"\nAdmin portal: {settings.frontend_origins.split(',')[0].rstrip('/')}/admin?ticket={ticket_id}\n"
        )

    db.support_tickets.update_one(
        {"_id": ticket["_id"]},
        {
            "$push": {"messages": message},
            "$set": {"updated_at": now, "notification_status": "pending"},
        },
    )
    notification_status = send_support_email(recipients, subject, body)
    db.support_tickets.update_one(
        {"_id": ticket["_id"]},
        {"$set": {"notification_status": notification_status}},
    )
    ticket.setdefault("messages", []).append(message)
    ticket["updated_at"] = now
    ticket["notification_status"] = notification_status
    return serialize_ticket(ticket, include_requester=is_admin)
