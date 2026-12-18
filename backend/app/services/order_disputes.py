from datetime import datetime, timezone

from fastapi import HTTPException


DISPUTABLE_ORDER_STATUSES = {"paid", "in_progress", "submitted", "delivered"}
DISPUTABLE_PAYOUT_STATUSES = {"held", "not_ready", "transfer_failed", "eligible"}


def open_order_dispute(db, order: dict, student_id: str, ticket_id: str):
    if order.get("student_id") != student_id:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.get("payment_status") not in ("captured", "paid"):
        raise HTTPException(
            status_code=409, detail="Only paid orders can be disputed."
        )
    if order.get("status") not in DISPUTABLE_ORDER_STATUSES:
        raise HTTPException(
            status_code=409, detail="This order is not eligible for a dispute."
        )
    if order.get("payout_status") not in DISPUTABLE_PAYOUT_STATUSES:
        raise HTTPException(
            status_code=409, detail="The helper payout is no longer on hold."
        )
    if order.get("dispute_status") == "open":
        raise HTTPException(
            status_code=409, detail="A dispute is already open for this order."
        )

    now = datetime.now(timezone.utc)
    result = db.marketplace_orders.update_one(
        {
            "_id": order["_id"],
            "student_id": student_id,
            "payment_status": {"$in": ["captured", "paid"]},
            "status": {"$in": list(DISPUTABLE_ORDER_STATUSES)},
            "payout_status": {"$in": list(DISPUTABLE_PAYOUT_STATUSES)},
            "dispute_status": {"$ne": "open"},
        },
        {
            "$set": {
                "dispute_status": "open",
                "dispute_ticket_id": ticket_id,
                "dispute_opened_at": now,
                "updated_at": now,
            }
        },
    )
    if result.modified_count != 1:
        raise HTTPException(
            status_code=409,
            detail="The order changed and the dispute could not be opened. Refresh and try again.",
        )


def sync_order_dispute_with_ticket(db, ticket: dict, status: str, admin_id: str):
    if ticket.get("category") != "dispute" or not ticket.get("deal_id"):
        return

    ticket_id = str(ticket["_id"])
    order = db.marketplace_orders.find_one(
        {"deal_id": ticket["deal_id"], "dispute_ticket_id": ticket_id}
    )
    if not order:
        raise HTTPException(
            status_code=409, detail="The order linked to this dispute was not found."
        )

    now = datetime.now(timezone.utc)
    if status == "resolved":
        update = {
            "$set": {
                "dispute_status": "resolved",
                "dispute_resolved_at": now,
                "dispute_resolved_by": admin_id,
                "updated_at": now,
            }
        }
    else:
        if order.get("payout_status") in ("released", "paid"):
            raise HTTPException(
                status_code=409,
                detail="A payout that has already been released cannot be paused.",
            )
        update = {
            "$set": {
                "dispute_status": "open",
                "updated_at": now,
            },
            "$unset": {
                "dispute_resolved_at": "",
                "dispute_resolved_by": "",
            },
        }

    db.marketplace_orders.update_one(
        {"_id": order["_id"], "dispute_ticket_id": ticket_id}, update
    )
