import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.db import get_db
from app.dependencies import get_current_user
from app.schemas import (
    EmailOtpRequest,
    EmailOtpVerifyRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.security import create_access_token, hash_password, verify_password
from app.services.support_mail import (
    send_transactional_email,
    transactional_email_configuration_error,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])

OTP_LIFETIME = timedelta(minutes=10)
OTP_RATE_WINDOW = timedelta(hours=1)
OTP_RESEND_COOLDOWN = timedelta(seconds=60)
OTP_MAX_SENDS_PER_WINDOW = 5
OTP_MAX_ATTEMPTS = 5


def _otp_hash(email: str, code: str) -> str:
    message = f"studynearby-registration:{email}:{code}".encode("utf-8")
    return hmac.new(
        settings.secret_key.encode("utf-8"), message, hashlib.sha256
    ).hexdigest()


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def public_user(user):
    return {
        "id": str(user["_id"]),
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
        "is_support_admin": bool(user.get("is_support_admin"))
        and user["email"].lower() in settings.support_admin_email_list,
        "city": user["city"],
        "locality": user.get("locality"),
        "created_at": user["created_at"],
    }


@router.post("/register/send-otp")
def send_registration_otp(payload: EmailOtpRequest, db=Depends(get_db)):
    email = str(payload.email).strip().lower()
    configuration_error = transactional_email_configuration_error()
    if configuration_error:
        db.email_verifications.delete_one({"email": email})
        raise HTTPException(503, configuration_error)

    if db.users.find_one({"email": email}):
        raise HTTPException(409, "An account with this email already exists")

    now = datetime.now(timezone.utc)
    challenge = db.email_verifications.find_one({"email": email})
    new_window = not challenge or now - _as_utc(
        challenge["window_started_at"]
    ) >= OTP_RATE_WINDOW

    if challenge and not new_window:
        if now - _as_utc(challenge["last_sent_at"]) < OTP_RESEND_COOLDOWN:
            raise HTTPException(429, "Please wait before requesting another code")
        if challenge["send_count"] >= OTP_MAX_SENDS_PER_WINDOW:
            raise HTTPException(429, "Too many codes requested. Try again later")

    code = f"{secrets.randbelow(1_000_000):06d}"
    window_started_at = now if new_window else challenge["window_started_at"]
    send_count = 1 if new_window else challenge["send_count"] + 1
    update = {
        "email": email,
        "otp_hash": _otp_hash(email, code),
        "otp_expires_at": now + OTP_LIFETIME,
        "last_sent_at": now,
        "window_started_at": window_started_at,
        "send_count": send_count,
        "attempts": 0,
        "verified_at": None,
        "cleanup_at": window_started_at + OTP_RATE_WINDOW,
    }

    if challenge:
        result = db.email_verifications.update_one(
            {"_id": challenge["_id"], "last_sent_at": challenge["last_sent_at"]},
            {"$set": update},
        )
        if result.modified_count != 1:
            raise HTTPException(429, "Please wait before requesting another code")
    else:
        try:
            db.email_verifications.insert_one(update)
        except DuplicateKeyError:
            raise HTTPException(429, "Please wait before requesting another code")

    email_sent = send_transactional_email(
        [email],
        "Your StudyNearby verification code",
        f"Your StudyNearby verification code is {code}. It expires in 10 minutes.",
    )
    if not email_sent:
        raise HTTPException(
            503, "Email verification is unavailable. Please try again later."
        )

    return {"message": "A verification code has been sent to your email"}


@router.post("/register/verify-otp")
def verify_registration_otp(payload: EmailOtpVerifyRequest, db=Depends(get_db)):
    email = str(payload.email).strip().lower()
    now = datetime.now(timezone.utc)
    challenge = db.email_verifications.find_one(
        {"email": email, "otp_expires_at": {"$gt": now}}
    )
    if not challenge:
        raise HTTPException(400, "The verification code is invalid or expired")
    if challenge.get("attempts", 0) >= OTP_MAX_ATTEMPTS:
        raise HTTPException(429, "Too many incorrect codes. Request a new code")
    if challenge.get("verified_at"):
        return {"message": "Email verified"}

    if not hmac.compare_digest(challenge["otp_hash"], _otp_hash(email, payload.code)):
        db.email_verifications.update_one(
            {
                "_id": challenge["_id"],
                "attempts": {"$lt": OTP_MAX_ATTEMPTS},
                "otp_expires_at": {"$gt": now},
            },
            {"$inc": {"attempts": 1}},
        )
        raise HTTPException(400, "The verification code is invalid or expired")

    result = db.email_verifications.update_one(
        {
            "_id": challenge["_id"],
            "attempts": {"$lt": OTP_MAX_ATTEMPTS},
            "verified_at": None,
            "otp_expires_at": {"$gt": now},
        },
        {"$set": {"verified_at": now}, "$unset": {"otp_hash": ""}},
    )
    if result.modified_count != 1:
        latest = db.email_verifications.find_one({"_id": challenge["_id"]})
        if not latest or not latest.get("verified_at"):
            raise HTTPException(400, "The verification code is invalid or expired")

    return {"message": "Email verified"}


@router.post(
    "/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED
)
def register(payload: RegisterRequest, db=Depends(get_db)):
    email = str(payload.email).lower()
    if db.users.find_one({"email": email}):
        raise HTTPException(409, "An account with this email already exists")

    now = datetime.now(timezone.utc)
    challenge = db.email_verifications.find_one_and_delete(
        {
            "email": email,
            "verified_at": {"$ne": None},
            "otp_expires_at": {"$gt": now},
        }
    )
    if not challenge:
        raise HTTPException(400, "Verify your email before creating an account")

    user = {
        "full_name": payload.full_name,
        "email": email,
        "password_hash": hash_password(payload.password),
        "role": payload.role,
        "city": payload.city,
        "locality": payload.locality,
        "is_active": True,
        "is_support_admin": False,
        "email_verified": True,
        "email_verified_at": challenge["verified_at"],
        "created_at": now,
    }
    try:
        result = db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(409, "An account with this email already exists")
    user["_id"] = result.inserted_id
    db.profiles.insert_one(
        {
            "user_id": str(result.inserted_id),
            "bio": None,
            "skills": None,
            "hourly_rate": None,
        }
    )
    return TokenResponse(
        access_token=create_access_token(str(result.inserted_id)),
        user=public_user(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db=Depends(get_db)):
    user = db.users.find_one({"email": str(payload.email).lower()})
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(401, "Incorrect email or password")
    if not user.get("is_active", True):
        raise HTTPException(403, "This account is disabled")
    return TokenResponse(
        access_token=create_access_token(str(user["_id"])), user=public_user(user)
    )


@router.get("/me", response_model=UserResponse)
def me(current_user=Depends(get_current_user)):
    return current_user
