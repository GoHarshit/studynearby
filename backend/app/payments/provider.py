import uuid
import hmac
import hashlib

import razorpay

from app.core.config import settings


class MockProvider:
    name = "mock"

    def __init__(self):
        # Local testing only. This in-memory state is lost
        # when the backend restarts.
        self.orders = {}
        self.payments = {}

    def create_order(self, amount_paise: int, receipt: str, notes: dict | None = None):
        order_id = f"mock_order_{uuid.uuid4().hex}"

        order = {
            "id": order_id,
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt,
            "status": "created",
            "notes": notes or {},
        }

        self.orders[order_id] = order

        return order

    def complete_mock_payment(self, order_id: str):
        order = self.orders.get(order_id)

        if not order:
            raise ValueError("Mock payment order not found.")

        payment_id = f"mock_payment_{uuid.uuid4().hex}"

        payment = {
            "id": payment_id,
            "order_id": order_id,
            "amount": order["amount"],
            "currency": "INR",
            "status": "captured",
            "method": "mock",
        }

        self.payments[payment_id] = payment

        return payment

    def verify_checkout_signature(
        self, order_id: str, payment_id: str, signature: str
    ) -> bool:
        payment = self.payments.get(payment_id)

        return bool(
            payment
            and payment["order_id"] == order_id
            and payment["status"] == "captured"
            and signature == "mock_signature"
        )

    def fetch_payment(self, payment_id: str):
        payment = self.payments.get(payment_id)

        if not payment:
            raise ValueError("Mock payment not found.")

        return payment

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        # Mock webhooks are not exposed as a public payment
        # verification mechanism.
        return False

    def create_refund(
        self, payment_id: str, amount_paise: int, notes: dict | None = None
    ):
        payment = self.fetch_payment(payment_id)

        if amount_paise <= 0 or amount_paise > payment["amount"]:
            raise ValueError("Invalid refund amount.")

        return {
            "id": f"mock_refund_{uuid.uuid4().hex}",
            "payment_id": payment_id,
            "amount": amount_paise,
            "currency": "INR",
            "status": "processed",
        }


class RazorpayProvider:
    name = "razorpay"

    def __init__(self):
        if not settings.razorpay_key_id:
            raise RuntimeError("RAZORPAY_KEY_ID is missing.")

        if not settings.razorpay_key_secret:
            raise RuntimeError("RAZORPAY_KEY_SECRET is missing.")

        self.client = razorpay.Client(
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
        )

    def create_order(self, amount_paise: int, receipt: str, notes: dict | None = None):
        return self.client.order.create(
            {
                "amount": amount_paise,
                "currency": "INR",
                "receipt": receipt,
                "notes": notes or {},
            }
        )

    def verify_checkout_signature(
        self, order_id: str, payment_id: str, signature: str
    ) -> bool:
        try:
            self.client.utility.verify_payment_signature(
                {
                    "razorpay_order_id": order_id,
                    "razorpay_payment_id": payment_id,
                    "razorpay_signature": signature,
                }
            )

            return True

        except Exception:
            return False

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        if not settings.razorpay_webhook_secret:
            return False

        expected = hmac.new(
            settings.razorpay_webhook_secret.encode("utf-8"), raw_body, hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(expected, signature)

    def fetch_payment(self, payment_id: str):
        return self.client.payment.fetch(payment_id)

    def create_refund(
        self, payment_id: str, amount_paise: int, notes: dict | None = None
    ):
        return self.client.payment.refund(
            payment_id, {"amount": amount_paise, "notes": notes or {}}
        )

    def create_linked_account(self, payload: dict):
        return self.client.account.create(payload)

    def fetch_linked_account(self, account_id: str):
        return self.client.account.fetch(account_id)

    def find_transfer_for_order(self, payment_id: str, order_id: str):
        response = self.client.payment.transfers(payment_id)
        transfers = (
            response.get("items", []) if isinstance(response, dict) else response
        )
        if not isinstance(transfers, list):
            raise RuntimeError("Razorpay returned an invalid transfer list")

        matches = [
            transfer
            for transfer in transfers
            if (transfer.get("notes") or {}).get("order_id") == order_id
        ]
        if len(matches) > 1:
            raise RuntimeError("Multiple Razorpay transfers match this order")
        return matches[0] if matches else None

    def create_held_transfer(
        self, payment_id: str, account_id: str, amount_paise: int, order_id: str
    ):
        response = self.client.payment.transfer(
            payment_id,
            {
                "transfers": [
                    {
                        "account": account_id,
                        "amount": amount_paise,
                        "currency": "INR",
                        "on_hold": True,
                        "notes": {"order_id": order_id},
                    }
                ]
            },
        )
        transfers = (
            response.get("items", []) if isinstance(response, dict) else response
        )
        if not isinstance(transfers, list) or len(transfers) != 1:
            raise RuntimeError("Razorpay did not return the held transfer")
        transfer = transfers[0]
        if transfer.get("on_hold") is not True and transfer.get("id"):
            transfer = self.client.transfer.fetch(transfer["id"])
        return transfer

    def release_transfer(self, transfer_id: str):
        transfer = self.client.transfer.fetch(transfer_id)
        if transfer.get("on_hold") is False:
            return transfer
        self.client.transfer.edit(transfer_id, {"on_hold": False})
        released_transfer = self.client.transfer.fetch(transfer_id)
        if released_transfer.get("on_hold") is not False:
            raise RuntimeError("Razorpay did not confirm the transfer release")
        return released_transfer


_provider = None


def get_provider():
    global _provider

    if _provider is not None:
        return _provider

    provider_name = settings.payment_provider.lower()

    if provider_name == "mock":
        _provider = MockProvider()

    elif provider_name == "razorpay":
        _provider = RazorpayProvider()

    else:
        raise ValueError(f"Unsupported payment provider: {provider_name}")

    return _provider
