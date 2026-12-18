from fastapi import HTTPException

from app.core.config import settings


def helper_payout_is_active(helper_id: str, db) -> bool:
    return bool(
        db.provider_accounts.find_one(
            {
                "user_id": helper_id,
                "provider": "razorpay",
                "onboarding_status": "activated",
            }
        )
    )


def helper_payout_is_submitted(helper_id: str, db) -> bool:
    record = db.provider_accounts.find_one(
        {"user_id": helper_id, "provider": "razorpay"}
    )
    if not record:
        return False
    if record.get("onboarding_status") == "activated":
        return True
    return bool(
        record.get("provider_account_id")
        and record.get("onboarding_status") == "pending"
    )


def helper_can_chat(helper_id: str, db) -> bool:
    return (
        settings.payment_provider.lower() == "mock"
        or settings.razorpay_test_mode
        or helper_payout_is_submitted(helper_id, db)
    )


def helper_can_send_offers(helper_id: str, db) -> bool:
    return (
        settings.payment_provider.lower() == "mock"
        or settings.razorpay_test_mode
        or helper_payout_is_active(helper_id, db)
    )


def require_helper_payout_active(user: dict, db):
    if user.get("role") == "helper" and not helper_can_send_offers(user["id"], db):
        raise HTTPException(
            status_code=403,
            detail="Complete and verify payout setup in your profile before sending offers.",
        )


def require_helper_payout_submitted(user: dict, db):
    if user.get("role") == "helper" and not helper_can_chat(user["id"], db):
        raise HTTPException(
            status_code=403,
            detail="Submit your payout details in your profile before using chats.",
        )


def require_conversation_helper_active(conversation: dict, db):
    if not helper_can_send_offers(conversation["helper_id"], db):
        raise HTTPException(
            status_code=403,
            detail="Offers are unavailable until the helper completes payout verification.",
        )


def require_conversation_helper_submitted(conversation: dict, db):
    if not helper_can_chat(conversation["helper_id"], db):
        raise HTTPException(
            status_code=403,
            detail="Chat is unavailable until the helper submits payout details.",
        )
