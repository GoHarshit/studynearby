from bson import ObjectId
from bson.errors import InvalidId

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.db import get_db
from app.security import decode_access_token


bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    database=Depends(get_db),
):
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing authentication token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not credentials:
        raise unauthorized

    subject = decode_access_token(credentials.credentials)

    if not subject:
        raise unauthorized

    try:
        user_object_id = ObjectId(subject)

    except (InvalidId, TypeError):
        raise unauthorized

    user = database.users.find_one({"_id": user_object_id})

    if not user or not user.get("is_active", True):
        raise unauthorized

    email = user.get("email", "").lower()
    user["id"] = str(user.pop("_id"))
    user["is_support_admin"] = (
        bool(user.get("is_support_admin"))
        and email in settings.support_admin_email_list
    )

    return user


def get_support_admin(user=Depends(get_current_user)):
    if not user.get("is_support_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Support administrator access required",
        )
    return user
