from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError
from requests.exceptions import RequestException
from razorpay.errors import BadRequestError, GatewayError, ServerError

from app.core.config import settings
from app.payments.provider import get_provider


def utc_now():
    return datetime.now(timezone.utc)


def paise_from_rupees(amount_rupees: int) -> int:
    return int(amount_rupees) * 100


def calculate_order_amounts(amount_paise: int):
    if amount_paise <= 0:
        raise ValueError("Order amount must be greater than zero.")

    rate = settings.commission_rate_percent

    if not 0 <= rate <= 100:
        raise ValueError("Invalid commission rate.")

    commission_paise = (amount_paise * rate) // 100

    helper_payout_paise = amount_paise - commission_paise

    return {
        "amount_paise": amount_paise,
        "commission_paise": commission_paise,
        "helper_payout_paise": helper_payout_paise,
    }


def create_ledger_entry(
    db,
    order_id: str,
    entry_type: str,
    amount_paise: int,
    reference: str,
    metadata: dict | None = None,
):
    """
    Idempotent ledger insertion.
    The unique index on order_id + entry_type + reference
    prevents duplicate financial entries.
    """

    db.ledger_entries.update_one(
        {"order_id": order_id, "entry_type": entry_type, "reference": reference},
        {
            "$setOnInsert": {
                "order_id": order_id,
                "entry_type": entry_type,
                "amount_paise": amount_paise,
                "reference": reference,
                "metadata": metadata or {},
                "created_at": utc_now(),
            }
        },
        upsert=True,
    )


def _ensure_held_transfer(db, order: dict, payment_id: str):
    if order.get("provider_transfer_id"):
        return order

    account = db.provider_accounts.find_one(
        {
            "user_id": order["helper_id"],
            "provider": "razorpay",
            "onboarding_status": "activated",
        }
    )
    if not account:
        raise HTTPException(
            status_code=409, detail="Helper payout onboarding is not active."
        )

    provider = get_provider()
    try:
        transfer = provider.find_transfer_for_order(payment_id, order["_id"])
    except (
        BadRequestError,
        GatewayError,
        ServerError,
        RequestException,
        RuntimeError,
    ):
        raise HTTPException(
            status_code=502, detail="Could not verify the helper payout transfer."
        )

    if transfer is None:
        claim = db.marketplace_orders.update_one(
            {
                "_id": order["_id"],
                "payment_status": "captured",
                "provider_transfer_id": {"$exists": False},
                "$or": [
                    {"provider_transfer_state": {"$exists": False}},
                    {"provider_transfer_state": "failed"},
                    {
                        "provider_transfer_state": "creating",
                        "provider_transfer_attempted_at": {
                            "$lte": utc_now() - timedelta(minutes=5)
                        },
                    },
                ],
            },
            {
                "$set": {
                    "provider_transfer_state": "creating",
                    "provider_transfer_attempted_at": utc_now(),
                }
            },
        )
        if claim.modified_count != 1:
            latest = db.marketplace_orders.find_one({"_id": order["_id"]})
            if latest and latest.get("provider_transfer_id"):
                return latest
            raise HTTPException(
                status_code=409,
                detail="Helper payout transfer is being processed. Please retry.",
            )

        try:
            transfer = provider.create_held_transfer(
                payment_id=payment_id,
                account_id=account["provider_account_id"],
                amount_paise=int(order["helper_payout_paise"]),
                order_id=order["_id"],
            )
        except (
            BadRequestError,
            GatewayError,
            ServerError,
            RequestException,
            RuntimeError,
        ):
            db.marketplace_orders.update_one(
                {
                    "_id": order["_id"],
                    "provider_transfer_state": "creating",
                },
                {
                    "$set": {
                        "provider_transfer_state": "failed",
                        "updated_at": utc_now(),
                    }
                },
            )
            raise HTTPException(
                status_code=502, detail="Could not create the held helper payout."
            )

    if not transfer or not transfer.get("id") or transfer.get("on_hold") is not True:
        db.marketplace_orders.update_one(
            {"_id": order["_id"], "provider_transfer_id": {"$exists": False}},
            {
                "$set": {
                    "provider_transfer_state": "failed",
                    "payout_status": "transfer_failed",
                    "updated_at": utc_now(),
                }
            },
        )
        raise HTTPException(
            status_code=502,
            detail="The payment provider did not confirm the payout is held.",
        )

    db.marketplace_orders.update_one(
        {"_id": order["_id"], "payment_status": "captured"},
        {
            "$set": {
                "provider_transfer_id": transfer["id"],
                "provider_transfer_state": "held",
                "payout_status": "held",
                "updated_at": utc_now(),
            }
        },
    )
    updated_order = db.marketplace_orders.find_one({"_id": order["_id"]})
    if not updated_order or not updated_order.get("provider_transfer_id"):
        raise HTTPException(
            status_code=502, detail="Could not save the helper payout transfer."
        )
    return updated_order


def record_payment_captured(
    db,
    order_id: str,
    payment_id: str,
    provider_order_id: str,
    provider: str,
    raw_payment: dict | None = None,
):
    """
    Record a verified captured payment.

    This function is idempotent for repeated calls with the
    same payment. It does not release helper payout.
    """

    order = db.marketplace_orders.find_one(
        {"_id": order_id, "provider_order_id": provider_order_id}
    )

    if not order:
        raise HTTPException(status_code=404, detail="Marketplace order not found.")

    test_mode_without_route_account = bool(
        provider == "razorpay"
        and settings.razorpay_test_mode
        and not db.provider_accounts.find_one(
            {
                "user_id": order["helper_id"],
                "provider": "razorpay",
                "onboarding_status": "activated",
            }
        )
    )

    already_captured = order.get("payment_status") == "captured"
    if already_captured and order.get("provider_payment_id") != payment_id:
        raise HTTPException(
            status_code=409, detail="A different payment is already recorded."
        )

    if not already_captured and order.get("status") != "awaiting_payment":
        raise HTTPException(status_code=409, detail="Order is not awaiting payment.")

    now = utc_now()

    amounts = calculate_order_amounts(int(order["amount_paise"]))

    if not already_captured:
        # Atomic transition: only one request can capture this order.
        result = db.marketplace_orders.update_one(
            {
                "_id": order_id,
                "provider_order_id": provider_order_id,
                "status": "awaiting_payment",
                "payment_status": {"$ne": "captured"},
            },
            {
                "$set": {
                    "status": "paid",
                    "payment_status": "captured",
                    "provider_payment_id": payment_id,
                    "payment_provider": provider,
                    "commission_paise": amounts["commission_paise"],
                    "helper_payout_paise": amounts["helper_payout_paise"],
                    "payout_status": (
                        "not_ready" if test_mode_without_route_account else "held"
                    ),
                    "paid_at": now,
                    "updated_at": now,
                },
                "$push": {
                    "progress_history": {
                        "stage": "payment_received",
                        "actor_role": "system",
                        "created_at": now,
                    }
                },
            },
        )

        if result.modified_count == 0:
            latest = db.marketplace_orders.find_one({"_id": order_id})
            if (
                not latest
                or latest.get("payment_status") != "captured"
                or latest.get("provider_payment_id") != payment_id
            ):
                raise HTTPException(
                    status_code=409, detail="Order payment state changed. Please retry."
                )
            order = latest

    deal_id = order.get("deal_id")
    if deal_id and ObjectId.is_valid(deal_id):
        db.deals.update_one(
            {"_id": ObjectId(deal_id), "status": "payment_pending"},
            {"$set": {"status": "accepted", "updated_at": now}},
        )

    payment_record = {
        "order_id": order_id,
        "provider_order_id": provider_order_id,
        "provider_payment_id": payment_id,
        "provider": provider,
        "amount_paise": order["amount_paise"],
        "currency": "INR",
        "status": "captured",
        "updated_at": now,
    }
    if raw_payment is not None:
        payment_record["raw_payment"] = raw_payment

    try:
        db.payment_records.update_one(
            {"provider_order_id": provider_order_id},
            {"$set": payment_record, "$setOnInsert": {"created_at": now}},
            upsert=True,
        )
    except DuplicateKeyError:
        existing = db.payment_records.find_one({"provider_payment_id": payment_id})
        if (
            not existing
            or existing.get("provider_order_id") != provider_order_id
            or existing.get("order_id") != order_id
        ):
            raise

        db.payment_records.update_one(
            {"provider_payment_id": payment_id}, {"$set": payment_record}
        )

    # Financial ledger entries.
    create_ledger_entry(
        db=db,
        order_id=order_id,
        entry_type="customer_payment",
        amount_paise=order["amount_paise"],
        reference=payment_id,
    )

    create_ledger_entry(
        db=db,
        order_id=order_id,
        entry_type="platform_commission",
        amount_paise=amounts["commission_paise"],
        reference=payment_id,
    )

    create_ledger_entry(
        db=db,
        order_id=order_id,
        entry_type="helper_payout_hold",
        amount_paise=amounts["helper_payout_paise"],
        reference=payment_id,
    )

    updated_order = db.marketplace_orders.find_one({"_id": order_id})
    if provider == "razorpay":
        if not test_mode_without_route_account:
            updated_order = _ensure_held_transfer(db, updated_order, payment_id)

    return updated_order


def mark_payout_eligible(db, order_id: str, student_id: str):
    """
    Call this only after the student confirms delivery and
    the order has no open dispute.

    This marks payout eligibility. It does NOT transfer money.
    """

    order = db.marketplace_orders.find_one({"_id": order_id, "student_id": student_id})

    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    if order.get("status") != "completed":
        raise HTTPException(status_code=409, detail="Order is not completed.")

    if order.get("dispute_status") == "open":
        raise HTTPException(
            status_code=409, detail="Payout blocked because a dispute is open."
        )

    if order.get("payment_status") != "captured":
        raise HTTPException(status_code=409, detail="Payment has not been captured.")

    if order.get("payout_status") in ("eligible", "processing", "paid"):
        return order

    result = db.marketplace_orders.update_one(
        {
            "_id": order_id,
            "status": "completed",
            "payment_status": "captured",
            "payout_status": "held",
            "dispute_status": {"$ne": "open"},
        },
        {
            "$set": {
                "payout_status": "eligible",
                "payout_eligible_at": utc_now(),
                "updated_at": utc_now(),
            }
        },
    )

    if result.modified_count == 0:
        raise HTTPException(
            status_code=409, detail="Payout eligibility could not be updated."
        )

    return db.marketplace_orders.find_one({"_id": order_id})


def record_refund(db, order_id: str, refund_id: str, amount_paise: int, provider: str):
    """
    Record a refund already confirmed by the payment provider.
    This function does not initiate a refund.
    """

    order = db.marketplace_orders.find_one({"_id": order_id})

    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    if order.get("payment_status") != "captured":
        raise HTTPException(
            status_code=409, detail="Only captured payments can be refunded."
        )

    if amount_paise <= 0 or amount_paise > order["amount_paise"]:
        raise HTTPException(status_code=400, detail="Invalid refund amount.")

    now = utc_now()

    db.payment_records.update_one(
        {"provider_payment_id": order.get("provider_payment_id")},
        {
            "$set": {
                "refund_id": refund_id,
                "refund_amount_paise": amount_paise,
                "refund_status": "processed",
                "refunded_at": now,
            }
        },
    )

    db.marketplace_orders.update_one(
        {"_id": order_id},
        {
            "$set": {
                "payment_status": (
                    "refunded"
                    if amount_paise == order["amount_paise"]
                    else "partially_refunded"
                ),
                "payout_status": "held",
                "refund_id": refund_id,
                "updated_at": now,
            }
        },
    )

    create_ledger_entry(
        db=db,
        order_id=order_id,
        entry_type="customer_refund",
        amount_paise=amount_paise,
        reference=refund_id,
        metadata={"provider": provider},
    )

    return db.marketplace_orders.find_one({"_id": order_id})
