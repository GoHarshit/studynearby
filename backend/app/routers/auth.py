
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import ReturnDocument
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
from app.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.services.support_mail import (
    send_transactional_email,
    transactional_email_configuration_error,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])

# OTP security settings
OTP_LIFETIME = timedelta(minutes=10)
OTP_RATE_WINDOW = timedelta(hours=1)
OTP_RESEND_COOLDOWN = timedelta(seconds=60)

OTP_MAX_SENDS_PER_WINDOW = 5
OTP_MAX_ATTEMPTS = 5


def _otp_hash(email: str, code: str) -> str:
    message = (
        f"studynearby-registration:{email}:{code}"
    ).encode("utf-8")

    return hmac.new(
        settings.secret_key.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def public_user(user):
    return {
        "id": str(user["_id"]),
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
        "is_support_admin": (
            bool(user.get("is_support_admin"))
            and user["email"].lower()
            in settings.support_admin_email_list
        ),
        "city": user["city"],
        "locality": user.get("locality"),
        "created_at": user["created_at"],
    }


# ---------------------------------------------------------
# SEND REGISTRATION OTP
# ---------------------------------------------------------

@router.post("/register/send-otp")
def send_registration_otp(
    payload: EmailOtpRequest,
    db=Depends(get_db),
):
    email = str(payload.email).strip().lower()

    # 1. Validate email configuration.
    configuration_error = (
        transactional_email_configuration_error()
    )

    if configuration_error:
        logger.error(
            "OTP email configuration error: %s",
            configuration_error,
        )

        raise HTTPException(
            status_code=503,
            detail="Email verification is not configured correctly.",
        )

    # 2. Prevent OTP requests for existing accounts.
    if db.users.find_one({"email": email}):
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists",
        )

    now = datetime.now(timezone.utc)

    challenge = db.email_verifications.find_one(
        {"email": email}
    )

    # 3. Determine whether a new rate-limit window is required.
    new_window = (
        not challenge
        or now - _as_utc(
            challenge["window_started_at"]
        ) >= OTP_RATE_WINDOW
    )

    if challenge and not new_window:

        last_sent_at = _as_utc(
            challenge["last_sent_at"]
        )

        if now - last_sent_at < OTP_RESEND_COOLDOWN:
            raise HTTPException(
                status_code=429,
                detail="Please wait before requesting another code",
            )

        if challenge["send_count"] >= OTP_MAX_SENDS_PER_WINDOW:
            raise HTTPException(
                status_code=429,
                detail="Too many codes requested. Try again later",
            )

    # 4. Generate a secure six-digit OTP.
    code = f"{secrets.randbelow(1_000_000):06d}"

    send_attempt_id = secrets.token_hex(16)

    window_started_at = (
        now
        if new_window
        else challenge["window_started_at"]
    )

    send_count = (
        1
        if new_window
        else challenge["send_count"] + 1
    )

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
        "send_attempt_id": send_attempt_id,
    }

    # 5. Preserve the previous challenge for rollback.
    previous_challenge = (
        {
            key: value
            for key, value in challenge.items()
            if key != "_id"
        }
        if challenge
        else None
    )

    inserted_id = None
    challenge_id = None

    if challenge:

        result = db.email_verifications.update_one(
            {
                "_id": challenge["_id"],
                "last_sent_at": challenge["last_sent_at"],
                "send_attempt_id": {
                    "$exists": False
                },
            },
            {
                "$set": update
            },
        )

        if result.modified_count != 1:
            raise HTTPException(
                status_code=429,
                detail="Another verification request is being processed. Please try again.",
            )

        challenge_id = challenge["_id"]

    else:

        try:
            result = db.email_verifications.insert_one(
                update
            )

            inserted_id = result.inserted_id
            challenge_id = inserted_id

        except DuplicateKeyError:
            raise HTTPException(
                status_code=429,
                detail="Another verification request is being processed. Please try again.",
            )

    # 6. Send the transactional email.
    email_sent = False

    try:
        email_sent = send_transactional_email(
            [email],
            "Your StudyNearby verification code",
            (
                f"Your StudyNearby verification code is {code}. "
                "It expires in 10 minutes."
            ),
        )

    except Exception:
        logger.exception(
            "StudyNearby OTP email delivery failed for recipient"
        )

    # 7. Roll back MongoDB changes if email delivery fails.
    if not email_sent:

        try:

            if previous_challenge is not None:

                db.email_verifications.replace_one(
                    {
                        "_id": challenge_id,
                        "send_attempt_id": send_attempt_id,
                    },
                    {
                        "_id": challenge_id,
                        **previous_challenge,
                    },
                )

            elif inserted_id is not None:

                db.email_verifications.delete_one(
                    {
                        "_id": inserted_id,
                        "send_attempt_id": send_attempt_id,
                    }
                )

        except Exception:
            logger.exception(
                "Failed to roll back OTP challenge after email failure"
            )

        raise HTTPException(
            status_code=503,
            detail="Email verification is unavailable. Please try again later.",
        )

    # 8. Remove the temporary sending identifier after success.
    db.email_verifications.update_one(
        {
            "_id": challenge_id,
            "send_attempt_id": send_attempt_id,
        },
        {
            "$unset": {
                "send_attempt_id": "",
            }
        },
    )

    return {
        "message": "A verification code has been sent to your email"
    }


# ---------------------------------------------------------
# VERIFY REGISTRATION OTP
# ---------------------------------------------------------

@router.post("/register/verify-otp")
def verify_registration_otp(
    payload: EmailOtpVerifyRequest,
    db=Depends(get_db),
):
    email = str(payload.email).strip().lower()

    now = datetime.now(timezone.utc)

    challenge = db.email_verifications.find_one(
        {
            "email": email,
            "otp_expires_at": {"$gt": now},
        }
    )

    if not challenge:
        raise HTTPException(
            status_code=400,
            detail="The verification code is invalid or expired",
        )

    if challenge.get("send_attempt_id"):
        raise HTTPException(
            status_code=409,
            detail="Email delivery is still being processed. Please retry shortly.",
        )

    if challenge.get("attempts", 0) >= OTP_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=429,
            detail="Too many incorrect codes. Request a new code",
        )

    if challenge.get("verified_at"):
        return {"message": "Email verified"}

    expected_hash = _otp_hash(
        email,
        payload.code,
    )

    if not hmac.compare_digest(
        challenge["otp_hash"],
        expected_hash,
    ):

        db.email_verifications.update_one(
            {
                "_id": challenge["_id"],
                "attempts": {"$lt": OTP_MAX_ATTEMPTS},
                "otp_expires_at": {"$gt": now},
                "verified_at": None,
            },
            {
                "$inc": {
                    "attempts": 1,
                }
            },
        )

        raise HTTPException(
            status_code=400,
            detail="The verification code is invalid or expired",
        )

    result = db.email_verifications.update_one(
        {
            "_id": challenge["_id"],
            "attempts": {"$lt": OTP_MAX_ATTEMPTS},
            "verified_at": None,
            "otp_expires_at": {"$gt": now},
            "send_attempt_id": {"$exists": False},
            "otp_hash": expected_hash,
        },
        {
            "$set": {
                "verified_at": now,
            },
            "$unset": {
                "otp_hash": "",
            },
        },
    )

    if result.modified_count != 1:

        latest = db.email_verifications.find_one(
            {"_id": challenge["_id"]}
        )

        if not latest or not latest.get("verified_at"):
            raise HTTPException(
                status_code=400,
                detail="The verification code is invalid or expired",
            )

    return {
        "message": "Email verified"
    }


# ---------------------------------------------------------
# REGISTER USER AFTER EMAIL VERIFICATION
# ---------------------------------------------------------

@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    payload: RegisterRequest,
    db=Depends(get_db),
):
    email = str(payload.email).strip().lower()

    if db.users.find_one({"email": email}):
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists",
        )

    now = datetime.now(timezone.utc)

    # Atomically consume the verified OTP challenge.
    challenge = db.email_verifications.find_one_and_delete(
        {
            "email": email,
            "verified_at": {"$ne": None},
            "otp_expires_at": {"$gt": now},
            "send_attempt_id": {"$exists": False},
        },
        projection={
            "verified_at": 1,
        },
        return_document=ReturnDocument.BEFORE,
    )

    if not challenge:
        raise HTTPException(
            status_code=400,
            detail="Verify your email before creating an account",
        )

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
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists",
        )

    user["_id"] = result.inserted_id

    try:
        db.profiles.insert_one(
            {
                "user_id": str(result.inserted_id),
                "bio": None,
                "skills": None,
                "hourly_rate": None,
            }
        )

    except Exception:
        logger.exception(
            "Profile creation failed for newly registered user"
        )

        # Avoid leaving a user without their profile.
        db.users.delete_one(
            {"_id": result.inserted_id}
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to complete registration. Please try again.",
        )

    return TokenResponse(
        access_token=create_access_token(
            str(result.inserted_id)
        ),
        user=public_user(user),
    )


# ---------------------------------------------------------
# LOGIN
# ---------------------------------------------------------

@router.post(
    "/login",
    response_model=TokenResponse,
)
def login(
    payload: LoginRequest,
    db=Depends(get_db),
):
    email = str(payload.email).strip().lower()

    user = db.users.find_one(
        {"email": email}
    )

    if not user or not verify_password(
        payload.password,
        user["password_hash"],
    ):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
        )

    if not user.get("is_active", True):
        raise HTTPException(
            status_code=403,
            detail="This account is disabled",
        )

    return TokenResponse(
        access_token=create_access_token(
            str(user["_id"])
        ),
        user=public_user(user),
    )


# ---------------------------------------------------------
# CURRENT USER
# ---------------------------------------------------------

@router.get(
    "/me",
    response_model=UserResponse,
)
def me(
    current_user=Depends(get_current_user),
):
    return current_user
