import uuid
from datetime import datetime, timezone

from fastapi import HTTPException


class MockProvider:
    name = "mock"

    def __init__(self):
        # In-memory storage for development only.
        self.orders = {}
        self.payments = {}
        self.transfers = {}

    # =====================================
    # CREATE MOCK ORDER
    # =====================================

    def create_order(self, amount_paise: int, receipt: str) -> dict:
        if amount_paise <= 0:
            raise HTTPException(status_code=400, detail="Invalid payment amount.")

        order_id = f"order_mock_{uuid.uuid4().hex[:16]}"

        order = {
            "id": order_id,
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt,
            "status": "created",
            "created_at": datetime.now(timezone.utc),
        }

        self.orders[order_id] = order

        return order

    # =====================================
    # SIMULATE PAYMENT
    # =====================================

    def complete_order(self, order_id: str) -> dict:
        order = self.orders.get(order_id)

        if not order:
            raise HTTPException(status_code=404, detail="Mock order not found.")

        if order["status"] == "paid":
            return {
                "order_id": order_id,
                "payment_id": order["payment_id"],
                "status": "captured",
                "captured": True,
            }

        payment_id = f"pay_mock_{uuid.uuid4().hex[:16]}"

        payment = {
            "id": payment_id,
            "order_id": order_id,
            "amount": order["amount"],
            "currency": "INR",
            "status": "captured",
            "captured": True,
            "created_at": datetime.now(timezone.utc),
        }

        self.payments[payment_id] = payment

        order["status"] = "paid"
        order["payment_id"] = payment_id

        return payment

    # =====================================
    # FETCH PAYMENT
    # =====================================

    def fetch_payment(self, payment_id: str) -> dict:
        payment = self.payments.get(payment_id)

        if not payment:
            raise HTTPException(status_code=404, detail="Mock payment not found.")

        return payment

    # =====================================
    # CREATE HELD TRANSFER
    # =====================================

    def create_held_transfer(
        self, payment_id: str, linked_account_id: str, amount_paise: int, order_id: int
    ) -> dict:
        payment = self.fetch_payment(payment_id)

        if not payment["captured"]:
            raise HTTPException(
                status_code=400, detail="Payment has not been captured."
            )

        if amount_paise <= 0 or amount_paise > payment["amount"]:
            raise HTTPException(status_code=400, detail="Invalid transfer amount.")

        transfer_id = f"trf_mock_{uuid.uuid4().hex[:16]}"

        transfer = {
            "id": transfer_id,
            "payment_id": payment_id,
            "linked_account_id": linked_account_id,
            "order_id": order_id,
            "amount": amount_paise,
            "on_hold": True,
            "status": "created",
        }

        self.transfers[transfer_id] = transfer

        return transfer

    # =====================================
    # RELEASE HELD TRANSFER
    # =====================================

    def release_transfer(self, transfer_id: str) -> dict:
        transfer = self.transfers.get(transfer_id)

        if not transfer:
            raise HTTPException(status_code=404, detail="Mock transfer not found.")

        if transfer["status"] == "processed":
            return transfer

        transfer["on_hold"] = False
        transfer["status"] = "processed"

        return transfer
