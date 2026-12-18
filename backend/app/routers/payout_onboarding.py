import logging
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from razorpay.errors import BadRequestError, GatewayError, ServerError
from requests.exceptions import RequestException

from app.core.config import settings
from app.db import get_db
from app.dependencies import get_current_user
from app.payments.provider import get_provider
from app.schemas import PayoutOnboardingRequest

router = APIRouter(prefix="/payout-onboarding", tags=["Payout Onboarding"])

PROVIDER_ERRORS = (BadRequestError, GatewayError, ServerError, RequestException)
logger = logging.getLogger(__name__)


def _safe_provider_error(exc, sensitive_values: list[str]) -> str:
    if isinstance(exc, RequestException):
        status_code = exc.response.status_code if exc.response is not None else None
        suffix = f" (HTTP {status_code})" if status_code else ""
        return f"Could not connect to Razorpay to submit payout details{suffix}."

    message = str(exc).strip()
    for value in sensitive_values:
        if value:
            message = re.sub(re.escape(value), "[redacted]", message, flags=re.IGNORECASE)
    return message[:500] or "Razorpay returned an unspecified onboarding error."


def _configured_provider():
    try:
        return get_provider()
    except (RuntimeError, ValueError):
        raise HTTPException(
            status_code=503,
            detail="Razorpay Route is not configured correctly on the server.",
        )


def _readiness(account: dict) -> tuple[str, str, str]:
    product = account.get("product_config") or {}
    activation_status = product.get("activation_status", "pending")
    configuration = product.get("active_configuration") or {}
    settlement_accounts = (
        configuration.get("settlement_accounts")
        or product.get("settlement_accounts")
        or account.get("settlement_accounts")
        or []
    )
    verification_status = (
        settlement_accounts[0].get("verification_status", "pending")
        if settlement_accounts
        else "pending"
    )
    is_active = bool(settlement_accounts) and all(
        entry.get("active") and entry.get("verification_status") == "verified"
        for entry in settlement_accounts
    )
    onboarding_status = (
        "activated" if activation_status == "activated" and is_active else "pending"
    )
    return onboarding_status, activation_status, verification_status


def _save_status(db, user_id: str, account: dict):
    account_id = account.get("id")
    if not account_id:
        raise HTTPException(
            status_code=502, detail="Razorpay did not return a linked account ID."
        )

    onboarding_status, activation_status, verification_status = _readiness(account)
    now = datetime.now(timezone.utc)
    db.provider_accounts.update_one(
        {"user_id": user_id, "provider": "razorpay"},
        {
            "$set": {
                "provider_account_id": account_id,
                "onboarding_status": onboarding_status,
                "provider_status": account.get("status", "pending"),
                "route_activation_status": activation_status,
                "settlement_verification_status": verification_status,
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )
    return {
        "provider": "razorpay",
        "status": onboarding_status,
        "route_activation_status": activation_status,
        "settlement_verification_status": verification_status,
        "can_chat": onboarding_status in ("pending", "activated"),
        "can_send_offers": onboarding_status == "activated",
    }


def _refresh_status(db, user_id: str, record: dict, provider=None):
    provider = provider or _configured_provider()
    try:
        account = provider.fetch_linked_account(record["provider_account_id"])
    except PROVIDER_ERRORS:
        raise HTTPException(
            status_code=502, detail="Could not refresh payout onboarding status."
        )
    return _save_status(db, user_id, account)


@router.get("")
def payout_onboarding_status(
    user=Depends(get_current_user), db=Depends(get_db)
):
    if user.get("role") != "helper":
        raise HTTPException(
            status_code=403, detail="Payout onboarding is only available to helpers."
        )

    if settings.payment_provider.lower() == "mock":
        return {
            "provider": "mock",
            "status": "mock_mode",
            "can_chat": True,
            "can_send_offers": True,
            "message": (
                "Mock mode lets you contact students and send test offers without "
                "Razorpay onboarding. Complete and verify your PAN and bank details "
                "when live payouts are enabled. Mock payments and payouts do not "
                "move real money."
            ),
        }

    if settings.payment_provider.lower() != "razorpay":
        return {
            "provider": settings.payment_provider.lower(),
            "status": "unavailable",
            "can_chat": False,
            "can_send_offers": False,
            "message": (
                "Payout setup is unavailable because the configured payment "
                "provider does not support helper payouts."
            ),
        }

    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        return {
            "provider": "razorpay",
            "status": "unavailable",
            "can_chat": False,
            "can_send_offers": False,
            "message": (
                "Payout setup is unavailable because Razorpay credentials are "
                "missing from the server configuration. Ask the administrator to "
                "configure Razorpay Route before submitting PAN and bank details."
            ),
        }

    if settings.razorpay_test_mode:
        return {
            "provider": "razorpay",
            "status": "test_mode",
            "can_chat": True,
            "can_send_offers": True,
            "message": (
                "Razorpay test mode is enabled. You can contact students and send "
                "test offers; payments will appear in the Razorpay Test Mode "
                "dashboard. Complete Razorpay Route onboarding before accepting "
                "real payments or receiving payouts. Test payments do not move "
                "real money."
            ),
        }

    provider = _configured_provider()
    record = db.provider_accounts.find_one(
        {"user_id": user["id"], "provider": "razorpay"}
    )
    if not record:
        return {
            "provider": "razorpay",
            "status": "not_started",
            "can_chat": False,
            "can_send_offers": False,
        }

    return _refresh_status(db, user["id"], record, provider)


@router.post("")
def submit_payout_onboarding(
    payload: PayoutOnboardingRequest,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    if user.get("role") != "helper":
        raise HTTPException(
            status_code=403, detail="Payout onboarding is only available to helpers."
        )
    if settings.payment_provider.lower() != "razorpay":
        raise HTTPException(
            status_code=503,
            detail="Razorpay Route must be configured before submitting payout details.",
        )

    existing = db.provider_accounts.find_one(
        {"user_id": user["id"], "provider": "razorpay"}
    )
    if existing:
        return _refresh_status(db, user["id"], existing)

    provider = _configured_provider()
    account_payload = {
        "type": "route",
        "tnc_accepted": True,
        "reference_id": f"studynearby-helper-{user['id']}",
        "legal_business_name": payload.beneficiary_name,
        "business_type": "individual",
        "email": user["email"],
        "phone": payload.phone,
        "legal_info": {"pan": payload.pan},
        "settlement_accounts": [
            {
                "method": "bank_account",
                "bank_account": {
                    "account_number": payload.account_number,
                    "beneficiary_name": payload.beneficiary_name,
                    "code_type": "ifsc",
                    "code": payload.ifsc,
                    "currency": "INR",
                    "is_default": True,
                },
            }
        ],
    }

    try:
        account = provider.create_linked_account(account_payload)
    except PROVIDER_ERRORS as exc:
        safe_message = _safe_provider_error(
            exc,
            [
                payload.pan,
                payload.phone,
                payload.beneficiary_name,
                payload.account_number,
                payload.ifsc,
                user["email"],
            ],
        )
        status_code = (
            exc.response.status_code
            if isinstance(exc, RequestException) and exc.response is not None
            else None
        )
        logger.warning(
            "Razorpay linked-account onboarding failed (type=%s, status=%s): %s",
            type(exc).__name__,
            status_code,
            safe_message,
        )
        raise HTTPException(
            status_code=502,
            detail=f"Razorpay could not process payout onboarding: {safe_message}",
        ) from exc

    return _save_status(db, user["id"], account)
