from datetime import datetime, timedelta, timezone
from uuid import uuid4

from bson import ObjectId

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from pymongo.errors import DuplicateKeyError

from app.db import get_db
from app.dependencies import get_current_user

from app.models.deal import DealCreate, DealCounter, create_deal_document
from app.models.helper_rating import HelperRatingCreate
from app.models.order_progress import OrderProgressCreate

from app.core.config import settings
from app.payments.provider import get_provider

from app.services.notifications import create_notification
from app.services.storage import (
    delete_private_file,
    get_private_file_path,
    upload_private_file,
    validate_private_upload,
)
from app.services.payout_access import (
    require_conversation_helper_active,
    require_helper_payout_active,
)
from app.services.websocket_manager import manager


router = APIRouter(prefix="/marketplace", tags=["Marketplace & Orders"])


# =========================================
# COMMON HELPERS
# =========================================


def serialize_document(document):
    if not document:
        return None

    result = dict(document)

    result["id"] = str(result.pop("_id"))

    return result


def record_offer_message(deal, conversation, content, db):
    created_at = deal["created_at"]
    message = {
        "conversation_id": deal["conversation_id"],
        "sender_id": deal["sender_id"],
        "message_type": "offer",
        "content": content,
        "deal_id": str(deal["_id"]),
        "created_at": created_at,
        "is_read": False,
        "read_at": None,
        "is_deleted": False,
    }
    result = db.messages.insert_one(message)
    db.conversations.update_one(
        {"_id": conversation["_id"], "status": "active"},
        {
            "$set": {
                "last_message": content[:200],
                "last_message_at": created_at,
                "updated_at": created_at,
            }
        },
    )
    return {
        "type": "chat_message",
        "id": str(result.inserted_id),
        "conversation_id": deal["conversation_id"],
        "sender_id": deal["sender_id"],
        "message_type": "offer",
        "content": content,
        "deal_id": str(deal["_id"]),
        "created_at": created_at.isoformat(),
        "is_read": False,
    }


def get_deal_or_404(deal_id, db):
    if not ObjectId.is_valid(deal_id):
        raise HTTPException(status_code=400, detail="Invalid deal ID")

    deal = db.deals.find_one({"_id": ObjectId(deal_id)})

    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")

    return deal


def get_conversation_or_404(conversation_id, user, db):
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

    require_conversation_helper_active(conversation, db)
    return conversation


def require_helper_payout_onboarding(user, db):
    require_helper_payout_active(user, db)


def delivery_delay_days(order):
    deadline = order.get("deadline")
    delivered_at = order.get("delivered_at")
    if not deadline or not delivered_at:
        return None
    return max(0, (delivered_at.date() - deadline.date()).days)


def progress_event(stage, actor_role, created_at, note=None):
    event = {
        "stage": stage,
        "actor_role": actor_role,
        "created_at": created_at,
    }
    if note:
        event["note"] = note
    return event


def order_progress_history(order):
    history = order.get("progress_history")
    if history is not None:
        return history

    history = [
        progress_event("request_accepted", "system", order.get("created_at"))
    ]
    if order.get("payment_status") in ("captured", "paid"):
        history.append(
            progress_event("payment_received", "system", order.get("paid_at"))
        )

    status = order.get("status")
    if status in ("in_progress", "submitted", "delivered", "completed"):
        history.append(
            progress_event(
                "work_started",
                "helper",
                order.get("started_at"),
                "Recorded before progress tracking was introduced."
                if not order.get("started_at")
                else None,
            )
        )
    if status in ("submitted", "delivered", "completed"):
        history.append(
            progress_event(
                "work_submitted",
                "helper",
                order.get("delivered_at"),
            )
        )
    if status == "completed":
        history.append(
            progress_event(
                "student_confirmed",
                "student",
                order.get("completed_at"),
            )
        )
        history.append(
            progress_event("completed", "system", order.get("completed_at"))
        )
    return history


def order_view(order):
    if not order:
        return None

    delay_days = delivery_delay_days(order)
    return {
        "id": str(order["_id"]),
        "ad_id": order["ad_id"],
        "deal_id": order["deal_id"],
        "conversation_id": order["conversation_id"],
        "student_id": order["student_id"],
        "helper_id": order["helper_id"],
        "amount_paise": order["amount_paise"],
        "commission_paise": order["commission_paise"],
        "helper_payout_paise": order["helper_payout_paise"],
        "status": order["status"],
        "payment_status": order["payment_status"],
        "payout_status": order["payout_status"],
        "deadline": order.get("deadline"),
        "delivered_at": order.get("delivered_at"),
        "completed_at": order.get("completed_at"),
        "delay_days": delay_days,
        "late_delivery": (delay_days or 0) > 0,
        "helper_rating": order.get("helper_rating"),
        "dispute_status": order.get("dispute_status"),
        "progress_history": order_progress_history(order),
        "delivery_attachment": (
            {
                "filename": order["delivery_attachment"]["filename"],
                "content_type": order["delivery_attachment"]["content_type"],
                "size": order["delivery_attachment"]["size"],
            }
            if order.get("delivery_attachment")
            else None
        ),
        "provider_order_id": order.get("provider_order_id"),
        "provider_transfer_id": order.get("provider_transfer_id"),
        "created_at": order["created_at"],
    }


def accept_mock_offer(deal, conversation, user, db):
    amount = deal["amount_paise"]
    commission = (amount * settings.commission_rate_percent) // 100
    payout = amount - commission
    now = datetime.now(timezone.utc)

    claim = db.assignment_ads.update_one(
        {"_id": ObjectId(deal["ad_id"]), "status": "open"},
        {"$set": {"status": "closed", "closed_reason": "assigned", "updated_at": now}},
    )

    if claim.modified_count != 1:
        raise HTTPException(
            status_code=409, detail="Advertisement has already been assigned"
        )

    accepted = db.deals.update_one(
        {"_id": deal["_id"], "status": "pending", "receiver_id": user["id"]},
        {"$set": {"status": "payment_pending", "updated_at": now}},
    )

    if accepted.modified_count != 1:
        db.assignment_ads.update_one(
            {
                "_id": ObjectId(deal["ad_id"]),
                "status": "closed",
                "closed_reason": "assigned",
            },
            {"$set": {"status": "open"}, "$unset": {"closed_reason": ""}},
        )
        raise HTTPException(status_code=409, detail="Deal has already been accepted")

    order = {
        "_id": uuid4().hex,
        "ad_id": deal["ad_id"],
        "deal_id": str(deal["_id"]),
        "conversation_id": deal["conversation_id"],
        "student_id": conversation["student_id"],
        "helper_id": conversation["helper_id"],
        "amount_paise": amount,
        "commission_paise": commission,
        "helper_payout_paise": payout,
        "deadline": deal.get("deadline"),
        "status": "awaiting_payment",
        "payment_status": "created",
        "payout_status": "not_ready",
        "progress_history": [
            progress_event("request_accepted", user["role"], now)
        ],
        "created_at": now,
        "updated_at": now,
    }

    try:
        provider = get_provider()
        provider_order = provider.create_order(
            amount,
            f"SN-{order['_id']}",
            notes={
                "marketplace_order_id": order["_id"],
                "student_id": conversation["student_id"],
            },
        )
        order["provider_order_id"] = provider_order["id"]
        order["payment_provider"] = provider.name
        db.marketplace_orders.insert_one(order)
        db.payment_records.insert_one(
            {
                "_id": uuid4().hex,
                "order_id": order["_id"],
                "provider": provider.name,
                "provider_order_id": provider_order["id"],
                "amount_paise": amount,
                "status": "created",
                "created_at": now,
            }
        )
    except Exception:
        db.marketplace_orders.delete_one({"_id": order["_id"]})
        db.assignment_ads.update_one(
            {
                "_id": ObjectId(deal["ad_id"]),
                "status": "closed",
                "closed_reason": "assigned",
            },
            {"$set": {"status": "open"}, "$unset": {"closed_reason": ""}},
        )
        db.deals.update_one(
            {"_id": deal["_id"], "status": "payment_pending"},
            {"$set": {"status": "pending"}},
        )
        raise

    db.deals.update_many(
        {
            "ad_id": deal["ad_id"],
            "_id": {"$ne": deal["_id"]},
            "status": {"$in": ["pending", "countered"]},
        },
        {"$set": {"status": "superseded", "updated_at": now}},
    )

    create_notification(
        db=db,
        user_id=deal["sender_id"],
        title="Payment Required to Finalize Offer",
        message="The other participant is ready to proceed. The offer is finalized after payment.",
        notification_type="deal_payment_pending",
        data={"deal_id": str(deal["_id"]), "order_id": order["_id"]},
    )

    return {
        "message": "Payment is required to finalize this offer.",
        "order": order_view(order),
        "checkout": {
            "provider": provider.name,
            "key_id": None,
            "provider_order_id": provider_order["id"],
            "amount_paise": amount,
            "currency": "INR",
        },
        "commission_rate_percent": settings.commission_rate_percent,
    }


# =========================================
# CREATE OFFER
# =========================================


@router.post("/conversations/{conversation_id}/deals", status_code=201)
async def create_offer(
    conversation_id: str,
    payload: DealCreate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    if user["role"] not in ("helper", "student"):
        raise HTTPException(
            status_code=403, detail="Only conversation participants can create offers"
        )

    require_helper_payout_onboarding(user, db)
    conversation = get_conversation_or_404(conversation_id, user, db)

    ad = db.assignment_ads.find_one(
        {"_id": ObjectId(conversation["ad_id"]), "status": "open"}
    )

    if not ad:
        raise HTTPException(
            status_code=409, detail="Advertisement is no longer accepting offers"
        )

    # The student's maximum guides their own offers, not helper proposals.
    if (
        user["id"] != conversation["helper_id"]
        and ad.get("budget_max_paise") is not None
        and payload.amount_paise > ad["budget_max_paise"]
    ):
        raise HTTPException(
            status_code=400, detail="Offer exceeds the advertised maximum budget"
        )

    # Prevent multiple pending offers in one conversation.
    pending = db.deals.find_one(
        {"conversation_id": conversation_id, "status": "pending"}
    )

    if pending:
        raise HTTPException(status_code=409, detail="A pending offer already exists")

    receiver_id = (
        conversation["student_id"]
        if user["id"] == conversation["helper_id"]
        else conversation["helper_id"]
    )

    deal = create_deal_document(
        conversation_id=conversation_id,
        ad_id=conversation["ad_id"],
        sender_id=user["id"],
        receiver_id=receiver_id,
        deal=payload,
    )

    deal["_id"] = ObjectId()

    db.deals.insert_one(deal)
    offer_message = record_offer_message(
        deal,
        conversation,
        f"Offer sent: ₹{deal['amount_paise'] / 100:.2f}",
        db,
    )

    notification = create_notification(
        db=db,
        user_id=receiver_id,
        title="New Assignment Offer",
        message=f"{user['full_name']} has sent you an offer.",
        notification_type="new_offer",
        data={
            "deal_id": str(deal["_id"]),
            "conversation_id": conversation_id,
            "ad_id": conversation["ad_id"],
        },
    )
    await manager.broadcast(conversation_id, offer_message)
    await manager.send_to_user(receiver_id, notification)

    return {"deal": serialize_document(deal), "notification": notification["id"]}


# =========================================
# COUNTER OFFER
# =========================================


@router.post("/deals/{deal_id}/counter", status_code=201)
async def counter_offer(
    deal_id: str,
    payload: DealCounter,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    original = get_deal_or_404(deal_id, db)

    # Only the receiver can counter the current offer.
    if original["receiver_id"] != user["id"]:
        raise HTTPException(
            status_code=403, detail="Only the offer receiver can submit a counter-offer"
        )

    require_helper_payout_onboarding(user, db)

    if original["status"] != "pending":
        raise HTTPException(status_code=409, detail="This offer is no longer pending")

    conversation = get_conversation_or_404(original["conversation_id"], user, db)

    ad = db.assignment_ads.find_one(
        {"_id": ObjectId(original["ad_id"]), "status": "open"}
    )

    if not ad:
        raise HTTPException(
            status_code=409, detail="Advertisement is no longer available"
        )

    # The student's maximum guides their own counteroffers, not helper proposals.
    if (
        user["id"] != conversation["helper_id"]
        and ad.get("budget_max_paise") is not None
        and payload.amount_paise > ad["budget_max_paise"]
    ):
        raise HTTPException(
            status_code=400,
            detail="Counter-offer exceeds the advertised maximum budget",
        )

    now = datetime.now(timezone.utc)

    # Atomically mark the original offer as countered.
    result = db.deals.update_one(
        {"_id": original["_id"], "status": "pending"},
        {"$set": {"status": "countered", "updated_at": now}},
    )

    if result.modified_count != 1:
        raise HTTPException(status_code=409, detail="Offer has already been changed")

    counter = create_deal_document(
        conversation_id=original["conversation_id"],
        ad_id=original["ad_id"],
        sender_id=user["id"],
        receiver_id=original["sender_id"],
        deal=payload,
        parent_deal_id=str(original["_id"]),
    )

    counter["_id"] = ObjectId()

    try:
        db.deals.insert_one(counter)

    except Exception:
        # Restore original offer if counter insertion fails.
        db.deals.update_one(
            {"_id": original["_id"], "status": "countered"},
            {"$set": {"status": "pending", "updated_at": datetime.now(timezone.utc)}},
        )

        raise

    counter_message = record_offer_message(
        counter,
        conversation,
        f"Counter-offer sent: ₹{counter['amount_paise'] / 100:.2f}",
        db,
    )
    notification = create_notification(
        db=db,
        user_id=original["sender_id"],
        title="Counter Offer Received",
        message=f"{user['full_name']} has submitted a counter-offer.",
        notification_type="counter_offer",
        data={
            "deal_id": str(counter["_id"]),
            "conversation_id": original["conversation_id"],
            "ad_id": original["ad_id"],
        },
    )
    await manager.broadcast(original["conversation_id"], counter_message)
    await manager.send_to_user(original["sender_id"], notification)

    return {"deal": serialize_document(counter), "notification": notification["id"]}


# =========================================
# LIST MY DEALS
# =========================================


@router.get("/deals")
def list_deals(user=Depends(get_current_user), db=Depends(get_db)):
    query = {"$or": [{"sender_id": user["id"]}, {"receiver_id": user["id"]}]}

    cursor = db.deals.find(query).sort("created_at", -1).limit(200)

    result = []

    for deal in cursor:
        item = serialize_document(deal)

        ad = (
            db.assignment_ads.find_one({"_id": ObjectId(deal["ad_id"])})
            if ObjectId.is_valid(deal["ad_id"])
            else None
        )

        item["ad_title"] = ad["title"] if ad else "Advertisement"

        item["is_sender"] = deal["sender_id"] == user["id"]
        conversation = (
            db.conversations.find_one({"_id": ObjectId(deal["conversation_id"])})
            if ObjectId.is_valid(deal.get("conversation_id", ""))
            else None
        )
        if conversation:
            helper_id = conversation["helper_id"]
            helper_profile = db.profiles.find_one({"user_id": helper_id}) or {}
            item["helper_id"] = helper_id
            item["helper_availability"] = helper_profile.get(
                "availability", "unavailable"
            )

        result.append(item)

    return result


# =========================================
# ACCEPT OFFER AND CREATE ORDER
# =========================================


@router.post("/deals/{deal_id}/accept")
def accept_deal(deal_id: str, user=Depends(get_current_user), db=Depends(get_db)):
    deal = get_deal_or_404(deal_id, db)

    if deal["receiver_id"] != user["id"]:
        raise HTTPException(
            status_code=403, detail="Only the offer receiver can accept this deal"
        )

    if deal["status"] == "payment_pending":
        order = db.marketplace_orders.find_one({"deal_id": str(deal["_id"])})
        if order:
            return {
                "message": "Payment is required to finalize this offer.",
                "order": order_view(order),
            }
        raise HTTPException(
            status_code=409, detail="Payment order is not available for this offer."
        )

    if deal["status"] != "pending":
        raise HTTPException(status_code=409, detail="Deal is no longer available")

    if db.marketplace_orders.find_one({"deal_id": str(deal["_id"])}):
        raise HTTPException(
            status_code=409, detail="An order already exists for this deal"
        )

    conversation = get_conversation_or_404(deal["conversation_id"], user, db)

    ad = db.assignment_ads.find_one({"_id": ObjectId(deal["ad_id"]), "status": "open"})

    if not ad:
        raise HTTPException(
            status_code=409, detail="Advertisement has already been assigned or closed"
        )

    if settings.payment_provider.lower() == "mock":
        return accept_mock_offer(deal, conversation, user, db)

    conversation = get_conversation_or_404(deal["conversation_id"], user, db)

    student_id = conversation["student_id"]
    helper_id = conversation["helper_id"]

    if settings.payment_provider.lower() == "razorpay":
        account = db.provider_accounts.find_one(
            {
                "user_id": helper_id,
                "provider": "razorpay",
                "onboarding_status": "activated",
            }
        )

        if not account and not settings.razorpay_test_mode:
            raise HTTPException(
                status_code=409, detail="Helper has not completed payment onboarding"
            )

        amount = deal["amount_paise"]

        commission = (amount * settings.commission_rate_percent) // 100

        payout = amount - commission

        now = datetime.now(timezone.utc)

        # Claim the advertisement first.
        claim = db.assignment_ads.update_one(
            {"_id": ObjectId(deal["ad_id"]), "status": "open"},
            {
                "$set": {
                    "status": "closed",
                    "closed_reason": "assigned",
                    "updated_at": now,
                }
            },
        )

        if claim.modified_count != 1:
            raise HTTPException(
                status_code=409, detail="Advertisement has already been assigned"
            )

        # Reserve the offer until the payment is captured.
        accepted = db.deals.update_one(
            {"_id": deal["_id"], "status": "pending", "receiver_id": user["id"]},
            {"$set": {"status": "payment_pending", "updated_at": now}},
        )

        if accepted.modified_count != 1:
            db.assignment_ads.update_one(
                {
                    "_id": ObjectId(deal["ad_id"]),
                    "status": "closed",
                    "closed_reason": "assigned",
                },
                {"$set": {"status": "open"}, "$unset": {"closed_reason": ""}},
            )

            raise HTTPException(
                status_code=409, detail="Deal has already been accepted"
            )

        order = {
            "_id": uuid4().hex,
            "ad_id": deal["ad_id"],
            "deal_id": str(deal["_id"]),
            "conversation_id": deal["conversation_id"],
            "student_id": conversation["student_id"],
            "helper_id": conversation["helper_id"],
            "amount_paise": amount,
            "commission_paise": commission,
            "helper_payout_paise": payout,
            "deadline": deal.get("deadline"),
            "status": "awaiting_payment",
            "payment_status": "created",
            "payout_status": "not_ready",
            "progress_history": [
                progress_event("request_accepted", user["role"], now)
            ],
            "created_at": now,
            "updated_at": now,
        }

        try:
            # Create payment provider order.
            provider = get_provider()
            provider_order = provider.create_order(amount, f"SN-{order['_id']}")

            order["provider_order_id"] = provider_order["id"]
            order["payment_provider"] = provider.name

            # Save order.
            db.marketplace_orders.insert_one(order)

            # Save payment record.
            db.payment_records.insert_one(
                {
                    "_id": uuid4().hex,
                    "order_id": order["_id"],
                    "provider": settings.payment_provider,
                    "provider_order_id": provider_order["id"],
                    "amount_paise": amount,
                    "status": "created",
                    "created_at": now,
                }
            )

        except Exception:
            # Roll back database state.
            db.marketplace_orders.delete_one({"_id": order["_id"]})

            db.assignment_ads.update_one(
                {
                    "_id": ObjectId(deal["ad_id"]),
                    "status": "closed",
                    "closed_reason": "assigned",
                },
                {"$set": {"status": "open"}, "$unset": {"closed_reason": ""}},
            )

            db.deals.update_one(
                {"_id": deal["_id"], "status": "payment_pending"},
                {"$set": {"status": "pending"}},
            )

            raise

        # Expire all other offers for this advertisement.
        db.deals.update_many(
            {
                "ad_id": deal["ad_id"],
                "_id": {"$ne": deal["_id"]},
                "status": {"$in": ["pending", "countered"]},
            },
            {"$set": {"status": "superseded", "updated_at": now}},
        )

        create_notification(
            db=db,
            user_id=deal["sender_id"],
            title="Payment Required to Finalize Offer",
            message="The other participant is ready to proceed. The offer is finalized after payment.",
            notification_type="deal_payment_pending",
            data={"deal_id": str(deal["_id"]), "order_id": order["_id"]},
        )

        return {
            "message": "Payment is required to finalize this offer.",
            "order": order_view(order),
            "checkout": {
                "provider": settings.payment_provider,
                "key_id": (
                    settings.razorpay_key_id
                    if settings.payment_provider.lower() == "razorpay"
                    else None
                ),
                "provider_order_id": provider_order["id"],
                "amount_paise": amount,
                "currency": "INR",
            },
            "commission_rate_percent": settings.commission_rate_percent,
        }


# =========================================
# REJECT OFFER
# =========================================


@router.post("/deals/{deal_id}/reject")
def reject_deal(deal_id: str, user=Depends(get_current_user), db=Depends(get_db)):
    deal = get_deal_or_404(deal_id, db)

    if deal["receiver_id"] != user["id"]:
        raise HTTPException(
            status_code=403, detail="Only the receiver can reject this offer"
        )

    result = db.deals.update_one(
        {"_id": deal["_id"], "status": "pending"},
        {"$set": {"status": "rejected", "updated_at": datetime.now(timezone.utc)}},
    )

    if result.modified_count != 1:
        raise HTTPException(status_code=409, detail="Offer is no longer pending")

    create_notification(
        db=db,
        user_id=deal["sender_id"],
        title="Offer Rejected",
        message="Your assignment offer was rejected.",
        notification_type="deal_rejected",
        data={"deal_id": str(deal["_id"])},
    )

    return {
        "message": "Offer rejected",
        "deal_id": str(deal["_id"]),
        "status": "rejected",
    }


# =========================================
# LIST MY ORDERS
# =========================================


@router.get("/orders")
def list_orders(user=Depends(get_current_user), db=Depends(get_db)):
    field = "student_id" if user["role"] == "student" else "helper_id"

    cursor = (
        db.marketplace_orders.find({field: user["id"]})
        .sort("created_at", -1)
        .limit(100)
    )

    result = []

    for order in cursor:
        deal = (
            db.deals.find_one({"_id": ObjectId(order["deal_id"])})
            if ObjectId.is_valid(order["deal_id"])
            else None
        )

        ad = (
            db.assignment_ads.find_one({"_id": ObjectId(order["ad_id"])})
            if ObjectId.is_valid(order["ad_id"])
            else None
        )

        item = order_view(order)

        item["title"] = ad["title"] if ad else "Assignment"

        item["scope"] = deal["scope"] if deal else ""

        result.append(item)

    return result


@router.post("/orders/{order_id}/start")
def start_order_work(
    order_id: str, user=Depends(get_current_user), db=Depends(get_db)
):
    if user["role"] != "helper":
        raise HTTPException(status_code=403, detail="Only helpers can start work")

    now = datetime.now(timezone.utc)
    result = db.marketplace_orders.update_one(
        {
            "_id": order_id,
            "helper_id": user["id"],
            "status": "paid",
            "payment_status": {"$in": ["captured", "paid"]},
        },
        {
            "$set": {"status": "in_progress", "started_at": now, "updated_at": now},
            "$push": {
                "progress_history": progress_event("work_started", "helper", now)
            },
        },
    )
    if result.modified_count != 1:
        raise HTTPException(
            status_code=409,
            detail="Only a paid order that has not started can be started.",
        )

    order = db.marketplace_orders.find_one({"_id": order_id})
    create_notification(
        db=db,
        user_id=order["student_id"],
        title="Work Started",
        message="Your helper has started work on the order.",
        notification_type="order_started",
        data={"order_id": order_id},
    )
    return order_view(order)


@router.post("/orders/{order_id}/progress")
def add_order_progress(
    order_id: str,
    payload: OrderProgressCreate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    if user["role"] != "helper":
        raise HTTPException(
            status_code=403, detail="Only helpers can post progress updates"
        )

    now = datetime.now(timezone.utc)
    result = db.marketplace_orders.update_one(
        {
            "_id": order_id,
            "helper_id": user["id"],
            "status": "in_progress",
            "payment_status": {"$in": ["captured", "paid"]},
        },
        {
            "$set": {"last_progress_at": now, "updated_at": now},
            "$push": {
                "progress_history": progress_event(
                    "progress_update", "helper", now, payload.note
                )
            },
        },
    )
    if result.modified_count != 1:
        raise HTTPException(
            status_code=409, detail="Progress can only be updated on started orders."
        )

    order = db.marketplace_orders.find_one({"_id": order_id})
    create_notification(
        db=db,
        user_id=order["student_id"],
        title="Order Progress Updated",
        message="Your helper posted a progress update.",
        notification_type="order_progress",
        data={"order_id": order_id},
    )
    return order_view(order)


# =========================================
# HELPER SUBMITS COMPLETED ASSIGNMENT
# =========================================


@router.post("/orders/{order_id}/deliver")
def mark_delivered(
    order_id: str,
    file: UploadFile = File(...),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    if user["role"] != "helper":
        raise HTTPException(
            status_code=403, detail="Only helpers can submit deliveries"
        )

    file_size = validate_private_upload(file)
    stored_file = upload_private_file(file, user["id"])
    now = datetime.now(timezone.utc)
    delivery_attachment = {
        "filename": stored_file["original_name"],
        "storage_key": stored_file["storage_path"],
        "content_type": stored_file["content_type"],
        "size": file_size,
        "uploaded_at": now,
    }

    result = db.marketplace_orders.update_one(
        {
            "_id": order_id,
            "helper_id": user["id"],
            "payment_status": {"$in": ["captured", "paid"]},
            "status": {"$in": ["paid", "in_progress"]},
        },
        {
            "$set": {
                "status": "submitted",
                "delivery_attachment": delivery_attachment,
                "delivered_at": now,
                "updated_at": now,
            },
            "$push": {
                "progress_history": progress_event("work_submitted", "helper", now)
            },
        },
    )

    if result.modified_count != 1:
        delete_private_file(stored_file["storage_path"])
        raise HTTPException(
            status_code=409,
            detail="Only paid orders that have not already been submitted can be delivered.",
        )

    order = db.marketplace_orders.find_one({"_id": order_id})

    create_notification(
        db=db,
        user_id=order["student_id"],
        title="Assignment Submitted",
        message="Your helper has uploaded the completed assignment for review.",
        notification_type="order_submitted",
        data={"order_id": order_id},
    )

    return order_view(order)


@router.get("/orders/{order_id}/delivery")
def download_order_delivery(
    order_id: str, user=Depends(get_current_user), db=Depends(get_db)
):
    order = db.marketplace_orders.find_one({"_id": order_id})
    if not order or user["id"] not in (order["student_id"], order["helper_id"]):
        raise HTTPException(status_code=404, detail="Delivery not found.")

    delivery = order.get("delivery_attachment")
    if not delivery:
        raise HTTPException(status_code=404, detail="Delivery not found.")

    path = get_private_file_path(delivery["storage_key"])
    return FileResponse(
        path,
        media_type=delivery["content_type"],
        filename=delivery["filename"],
        content_disposition_type="attachment",
    )


# =========================================
# STUDENT CONFIRMS COMPLETION
# =========================================


@router.post("/orders/{order_id}/confirm")
def confirm_completion(
    order_id: str, user=Depends(get_current_user), db=Depends(get_db)
):
    if user["role"] != "student":
        raise HTTPException(
            status_code=403, detail="Only students can confirm completion"
        )

    order = db.marketplace_orders.find_one({"_id": order_id, "student_id": user["id"]})

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order["status"] not in ("submitted", "delivered"):
        raise HTTPException(
            status_code=409, detail="Assignment must be submitted first"
        )

    if order.get("dispute_status") == "open":
        raise HTTPException(
            status_code=409, detail="Payout is blocked while a dispute is open"
        )

    if order["payment_status"] not in ("captured", "paid"):
        raise HTTPException(status_code=409, detail="Order payment is not complete")

    if order["payout_status"] == "released":
        return order_view(order)

    is_mock_payment = settings.payment_provider.lower() == "mock"

    payout_status = order.get("payout_status")
    release_started_at = order.get("payout_release_started_at")
    release_is_stale = False
    if release_started_at:
        if release_started_at.tzinfo is None:
            release_started_at = release_started_at.replace(tzinfo=timezone.utc)
        release_is_stale = release_started_at <= datetime.now(
            timezone.utc
        ) - timedelta(minutes=5)

    if is_mock_payment:
        payout_is_ready = payout_status in ("held", "not_ready", None) or (
            payout_status == "releasing" and release_is_stale
        )
    else:
        payout_is_ready = bool(order.get("provider_transfer_id")) and (
            payout_status == "held"
            or (payout_status == "releasing" and release_is_stale)
        )

    if not payout_is_ready:
        raise HTTPException(
            status_code=409, detail="Payout is not ready. Contact support."
        )

    transfer_id = order.get("provider_transfer_id")
    if is_mock_payment and not transfer_id:
        transfer_id = f"mock_payout_{uuid4().hex}"

    # Claim payout release atomically.
    retryable_statuses = ["held", "not_ready", None] if is_mock_payment else ["held"]
    claim = db.marketplace_orders.update_one(
        {
            "_id": order_id,
            "status": {"$in": ["submitted", "delivered"]},
            "dispute_status": {"$ne": "open"},
            "$or": [
                {"payout_status": {"$in": retryable_statuses}},
                {
                    "payout_status": "releasing",
                    "payout_release_started_at": {
                        "$lte": datetime.now(timezone.utc) - timedelta(minutes=5)
                    },
                },
            ],
        },
        {
            "$set": {
                "payout_status": "releasing",
                "payout_release_started_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )

    if claim.modified_count != 1:
        raise HTTPException(status_code=409, detail="Payout is already being processed")

    try:
        if not is_mock_payment:
            get_provider().release_transfer(transfer_id)

        completed_at = datetime.now(timezone.utc)
        db.marketplace_orders.update_one(
            {
                "_id": order_id,
                "payout_status": "releasing",
                "dispute_status": {"$ne": "open"},
            },
            {
                "$set": {
                    "status": "completed",
                    "payout_status": "released",
                    "provider_transfer_id": transfer_id,
                    "completed_at": completed_at,
                    "updated_at": completed_at,
                },
                "$unset": {"payout_release_started_at": ""},
                "$push": {
                    "progress_history": {
                        "$each": [
                            progress_event(
                                "student_confirmed", "student", completed_at
                            ),
                            progress_event("completed", "system", completed_at),
                        ]
                    }
                },
            },
        )

    except Exception:
        # Keep release retryable.
        db.marketplace_orders.update_one(
            {"_id": order_id, "payout_status": "releasing"},
            {
                "$set": {"payout_status": "held"},
                "$unset": {"payout_release_started_at": ""},
            },
        )

        raise

    # Record payout in the ledger.
    db.ledger_entries.update_one(
        {
            "order_id": order_id,
            "entry_type": "helper_payout_release",
            "reference": transfer_id,
        },
        {
            "$setOnInsert": {
                "amount_paise": order["helper_payout_paise"],
                "created_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )

    create_notification(
        db=db,
        user_id=order["helper_id"],
        title="Payment Released",
        message="Your assignment payout has been released.",
        notification_type="payout_released",
        data={"order_id": order_id},
    )

    updated = db.marketplace_orders.find_one({"_id": order_id})

    return order_view(updated)


@router.post("/orders/{order_id}/rating", status_code=201)
def rate_helper(
    order_id: str,
    payload: HelperRatingCreate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    if user["role"] != "student":
        raise HTTPException(status_code=403, detail="Only students can rate helpers")

    order = db.marketplace_orders.find_one(
        {"_id": order_id, "student_id": user["id"]}
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order["status"] != "completed":
        raise HTTPException(
            status_code=409, detail="You can rate the helper after project completion"
        )
    if order.get("helper_rating"):
        raise HTTPException(status_code=409, detail="This project has already been rated")

    now = datetime.now(timezone.utc)
    delay_days = delivery_delay_days(order)
    rating = {
        "score": payload.score,
        "comment": payload.comment,
        "created_at": now,
        "late_delivery": (delay_days or 0) > 0,
        "delay_days": delay_days,
    }
    result = db.marketplace_orders.update_one(
        {
            "_id": order_id,
            "student_id": user["id"],
            "status": "completed",
            "helper_rating": {"$exists": False},
        },
        {"$set": {"helper_rating": rating, "updated_at": now}},
    )
    if result.modified_count != 1:
        raise HTTPException(
            status_code=409, detail="This project has already been rated"
        )

    return {"message": "Helper rating submitted", "rating": rating}
