import hashlib
import json

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Header

from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from app.db import get_db
from app.dependencies import get_current_user
from app.core.config import settings

from app.payments.provider import get_provider
from app.services.commerce import record_payment_captured


router = APIRouter(prefix="/payments", tags=["Payments"])


def utc_now():
    return datetime.now(timezone.utc)


def get_order_for_student(db, order_id: str, student_id: str):
    order = db.marketplace_orders.find_one({"_id": order_id, "student_id": student_id})

    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    return order


class PaymentVerify(BaseModel):
    razorpay_order_id: str = Field(min_length=1)
    razorpay_payment_id: str = Field(min_length=1)
    razorpay_signature: str = Field(min_length=1)


# ----------------------------------------
# PAYMENT CONFIGURATION
# ----------------------------------------


@router.get("/config")
def payment_config():
    provider_name = settings.payment_provider.lower()
    razorpay_configured = bool(
        settings.razorpay_key_id and settings.razorpay_key_secret
    )
    available = provider_name == "mock" or (
        provider_name == "razorpay" and razorpay_configured
    )

    return {
        "provider": provider_name,
        "razorpay_key_id": (
            settings.razorpay_key_id
            if provider_name == "razorpay" and razorpay_configured
            else None
        ),
        "currency": "INR",
        "available": available,
        "message": (
            None
            if available
            else "Payments are unavailable. The administrator must configure a supported payment provider and its server credentials."
        ),
    }


# ----------------------------------------
# CREATE CHECKOUT ORDER
# ----------------------------------------


@router.post("/checkout/{order_id}")
def create_checkout(order_id: str, user: dict = Depends(get_current_user)):
    if user.get("role") != "student":
        raise HTTPException(status_code=403, detail="Only students can make payments.")

    db = get_db()

    order = get_order_for_student(db, order_id, user["id"])

    if order.get("payment_status") == "captured":
        raise HTTPException(status_code=409, detail="This order has already been paid.")

    if order.get("status") != "awaiting_payment":
        raise HTTPException(
            status_code=409, detail="This order is not awaiting payment."
        )

    try:
        provider = get_provider()
    except (RuntimeError, ValueError):
        raise HTTPException(
            status_code=503,
            detail="The payment provider is not configured correctly on the server.",
        )

    # Reuse only an order created by the currently configured provider.
    if (
        order.get("provider_order_id")
        and order.get("payment_provider") == provider.name
    ):
        return {
            "order_id": order["provider_order_id"],
            "amount": order["amount_paise"],
            "currency": "INR",
            "provider": provider.name,
            "key_id": (
                settings.razorpay_key_id
                if provider.name == "razorpay"
                else None
            ),
        }

    previous_provider_order_id = order.get("provider_order_id")
    try:
        provider_order = provider.create_order(
            amount_paise=int(order["amount_paise"]),
            receipt=order_id,
            notes={"marketplace_order_id": order_id, "student_id": user["id"]},
        )

        provider_order_id = provider_order["id"]

    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Payment provider error: {str(exc)}"
        )

    now = utc_now()

    update_filter = {
        "_id": order_id,
        "student_id": user["id"],
        "status": "awaiting_payment",
        "payment_status": {"$ne": "captured"},
        "provider_order_id": (
            previous_provider_order_id
            if previous_provider_order_id
            else {"$in": [None, ""]}
        ),
    }
    result = db.marketplace_orders.update_one(
        update_filter,
        {
            "$set": {
                "provider_order_id": provider_order_id,
                "payment_provider": provider.name,
                "updated_at": now,
            }
        },
    )

    if result.modified_count == 0:
        latest = db.marketplace_orders.find_one({"_id": order_id})

        if not latest or latest.get("payment_status") == "captured":
            raise HTTPException(status_code=409, detail="Order payment state changed.")

        if (
            latest.get("provider_order_id") != provider_order_id
            or latest.get("payment_provider") != provider.name
        ):
            raise HTTPException(
                status_code=409, detail="Another checkout is already being initialized."
            )

    db.payment_records.update_one(
        {"provider_order_id": provider_order_id},
        {
            "$setOnInsert": {
                "order_id": order_id,
                "provider_order_id": provider_order_id,
                "provider": provider.name,
                "amount_paise": order["amount_paise"],
                "currency": "INR",
                "status": "created",
                "created_at": now,
            }
        },
        upsert=True,
    )

    return {
        "order_id": provider_order_id,
        "amount": order["amount_paise"],
        "currency": "INR",
        "provider": provider.name,
        "key_id": (settings.razorpay_key_id if provider.name == "razorpay" else None),
    }


# ----------------------------------------
# VERIFY RAZORPAY CHECKOUT
# ----------------------------------------


@router.post("/verify-checkout")
def verify_checkout(payload: PaymentVerify, user: dict = Depends(get_current_user)):
    if user.get("role") != "student":
        raise HTTPException(
            status_code=403, detail="Only students can verify payments."
        )

    db = get_db()
    provider = get_provider()

    order = db.marketplace_orders.find_one(
        {"provider_order_id": payload.razorpay_order_id, "student_id": user["id"]}
    )

    if not order:
        raise HTTPException(status_code=404, detail="Payment order not found.")

    if order.get("payment_status") == "captured":
        if order.get("provider_payment_id") == payload.razorpay_payment_id:
            record_payment_captured(
                db=db,
                order_id=order["_id"],
                payment_id=payload.razorpay_payment_id,
                provider_order_id=payload.razorpay_order_id,
                provider=provider.name,
            )
            return {"success": True, "message": "Payment already verified."}

        raise HTTPException(
            status_code=409, detail="A different payment is already recorded."
        )

    valid_signature = provider.verify_checkout_signature(
        order_id=payload.razorpay_order_id,
        payment_id=payload.razorpay_payment_id,
        signature=payload.razorpay_signature,
    )

    if not valid_signature:
        raise HTTPException(status_code=400, detail="Invalid payment signature.")

    try:
        payment = provider.fetch_payment(payload.razorpay_payment_id)

    except Exception:
        raise HTTPException(
            status_code=502, detail="Could not verify payment with provider."
        )

    if payment.get("order_id") != payload.razorpay_order_id:
        raise HTTPException(
            status_code=400, detail="Payment does not belong to this order."
        )

    if int(payment.get("amount", 0)) != int(order["amount_paise"]):
        raise HTTPException(
            status_code=400, detail="Payment amount does not match order amount."
        )

    if payment.get("currency") != "INR":
        raise HTTPException(status_code=400, detail="Invalid payment currency.")

    if payment.get("status") != "captured":
        raise HTTPException(
            status_code=409,
            detail=(
                "Payment is not captured yet. "
                "Wait for the payment provider confirmation."
            ),
        )

    updated_order = record_payment_captured(
        db=db,
        order_id=order["_id"],
        payment_id=payload.razorpay_payment_id,
        provider_order_id=payload.razorpay_order_id,
        provider=provider.name,
        raw_payment=dict(payment),
    )

    return {
        "success": True,
        "message": "Payment verified successfully.",
        "order_id": updated_order["_id"],
        "payment_status": updated_order["payment_status"],
        "order_status": updated_order["status"],
    }


# ----------------------------------------
# MOCK PAYMENT COMPLETION
# ----------------------------------------


@router.post("/mock/complete/{order_id}")
def complete_mock_payment(order_id: str, user: dict = Depends(get_current_user)):
    if settings.payment_provider.lower() != "mock":
        raise HTTPException(status_code=403, detail="Mock payments are disabled.")

    if user.get("role") != "student":
        raise HTTPException(status_code=403, detail="Only students can make payments.")

    db = get_db()

    order = get_order_for_student(db, order_id, user["id"])

    provider = get_provider()
    if provider.name != "mock":
        raise HTTPException(status_code=403, detail="Mock provider is not active.")

    if order.get("payment_status") == "captured":
        payment_id = order.get("provider_payment_id")
        if not payment_id or not order.get("provider_order_id"):
            raise HTTPException(
                status_code=409, detail="Captured order is missing payment identifiers."
            )
        order = record_payment_captured(
            db=db,
            order_id=order_id,
            payment_id=payment_id,
            provider_order_id=order["provider_order_id"],
            provider=provider.name,
        )
        return {
            "success": True,
            "message": "Payment already completed.",
            "order_id": order_id,
            "payment_status": order["payment_status"],
            "order_status": order["status"],
        }

    if order.get("status") != "awaiting_payment":
        raise HTTPException(status_code=409, detail="Order is not awaiting payment.")

    provider_order_id = order.get("provider_order_id")

    if not provider_order_id:
        raise HTTPException(
            status_code=400, detail="Create checkout before completing mock payment."
        )

    try:
        payment = provider.complete_mock_payment(provider_order_id)

        updated_order = record_payment_captured(
            db=db,
            order_id=order_id,
            payment_id=payment["id"],
            provider_order_id=provider_order_id,
            provider=provider.name,
            raw_payment=payment,
        )

        return {
            "success": True,
            "message": "Mock payment completed.",
            "order_id": updated_order["_id"],
            "payment_id": payment["id"],
            "payment_status": updated_order["payment_status"],
            "order_status": updated_order["status"],
        }

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Mock payment failed: {str(exc)}")


# ----------------------------------------
# RAZORPAY WEBHOOK
# ----------------------------------------


@router.post("/webhooks/razorpay")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str = Header(default="", alias="X-Razorpay-Signature"),
    x_razorpay_event_id: str = Header(default="", alias="X-Razorpay-Event-Id"),
):
    if settings.payment_provider.lower() != "razorpay":
        raise HTTPException(status_code=403, detail="Razorpay webhook is disabled.")

    raw_body = await request.body()

    provider = get_provider()

    # Verify exact raw request body.
    if not provider.verify_webhook_signature(raw_body, x_razorpay_signature):
        raise HTTPException(status_code=400, detail="Invalid webhook signature.")

    try:
        event = json.loads(raw_body.decode("utf-8"))

    except Exception:
        raise HTTPException(status_code=400, detail="Invalid webhook JSON.")

    db = get_db()

    event_type = event.get("event", "unknown")

    event_id = x_razorpay_event_id or hashlib.sha256(raw_body).hexdigest()

    now = utc_now()

    # Store webhook event exactly once.
    try:
        db.webhook_events.insert_one(
            {
                "provider_event_id": event_id,
                "provider": "razorpay",
                "event_type": event_type,
                "status": "received",
                "created_at": now,
                "processed_at": None,
            }
        )

    except DuplicateKeyError:
        existing = db.webhook_events.find_one({"provider_event_id": event_id})

        if existing and existing.get("status") == "processed":
            return {"success": True, "message": "Webhook already processed."}

        if existing and existing.get("status") == "ignored":
            return {"success": True, "message": "Webhook already handled."}

    # Atomically claim this event.
    claimed = db.webhook_events.update_one(
        {"provider_event_id": event_id, "status": {"$in": ["received", "failed"]}},
        {"$set": {"status": "processing", "processing_started_at": now}},
    )

    if claimed.modified_count == 0:
        existing = db.webhook_events.find_one({"provider_event_id": event_id})

        if existing and existing.get("status") == "processed":
            return {"success": True, "message": "Webhook already processed."}

        return JSONResponse(
            status_code=202,
            content={"success": True, "message": "Webhook is already being processed."},
        )

    try:
        # Ignore other event types safely.
        if event_type != "payment.captured":
            db.webhook_events.update_one(
                {"provider_event_id": event_id},
                {"$set": {"status": "ignored", "processed_at": utc_now()}},
            )

            return {"success": True, "message": "Event ignored."}

        payment = event.get("payload", {}).get("payment", {}).get("entity", {})

        payment_id = payment.get("id")
        provider_order_id = payment.get("order_id")

        if not payment_id or not provider_order_id:
            raise ValueError("Webhook payment details are incomplete.")

        order = db.marketplace_orders.find_one({"provider_order_id": provider_order_id})

        if not order:
            raise ValueError("Marketplace order not found.")

        if int(payment.get("amount", 0)) != int(order["amount_paise"]):
            raise ValueError("Webhook payment amount mismatch.")

        if payment.get("currency") != "INR":
            raise ValueError("Webhook payment currency mismatch.")

        if payment.get("status") != "captured":
            raise ValueError("Payment is not captured.")

        record_payment_captured(
            db=db,
            order_id=order["_id"],
            payment_id=payment_id,
            provider_order_id=provider_order_id,
            provider="razorpay",
            raw_payment=payment,
        )

        db.webhook_events.update_one(
            {"provider_event_id": event_id},
            {
                "$set": {
                    "status": "processed",
                    "processed_at": utc_now(),
                    "payment_id": payment_id,
                    "order_id": order["_id"],
                }
            },
        )

        return {"success": True, "message": "Payment webhook processed."}

    except Exception as exc:
        db.webhook_events.update_one(
            {"provider_event_id": event_id},
            {"$set": {"status": "failed", "error": str(exc), "failed_at": utc_now()}},
        )

        # Non-2xx response allows the provider to retry.
        raise HTTPException(status_code=500, detail="Webhook processing failed.")
