from datetime import datetime, timezone
from bson import ObjectId


# =========================================
# CREATE NOTIFICATION
# =========================================


def create_notification(
    db,
    user_id: str,
    title: str,
    message: str,
    notification_type: str,
    data: dict | None = None,
):
    notification = {
        "user_id": str(user_id),
        "title": title,
        "message": message,
        "type": notification_type,
        "data": data or {},
        "is_read": False,
        "created_at": datetime.now(timezone.utc),
        "read_at": None,
    }

    result = db.notifications.insert_one(notification)

    notification["id"] = str(result.inserted_id)

    return notification


# =========================================
# GET USER NOTIFICATIONS
# =========================================


def get_user_notifications(db, user_id: str, page: int = 1, limit: int = 20):
    page = max(page, 1)
    limit = min(max(limit, 1), 100)

    cursor = (
        db.notifications.find({"user_id": str(user_id)})
        .sort("created_at", -1)
        .skip((page - 1) * limit)
        .limit(limit)
    )

    notifications = []

    for item in cursor:
        item["id"] = str(item.pop("_id"))

        notifications.append(item)

    return notifications


# =========================================
# MARK NOTIFICATION AS READ
# =========================================


def mark_notification_read(db, notification_id: str, user_id: str):
    if not ObjectId.is_valid(notification_id):
        return False

    result = db.notifications.update_one(
        {"_id": ObjectId(notification_id), "user_id": str(user_id), "is_read": False},
        {"$set": {"is_read": True, "read_at": datetime.now(timezone.utc)}},
    )

    return result.modified_count == 1


# =========================================
# COUNT UNREAD NOTIFICATIONS
# =========================================


def count_unread_notifications(db, user_id: str):
    return db.notifications.count_documents({"user_id": str(user_id), "is_read": False})


# =========================================
# MARK ALL NOTIFICATIONS AS READ
# =========================================


def mark_all_notifications_read(db, user_id: str):
    result = db.notifications.update_many(
        {"user_id": str(user_id), "is_read": False},
        {"$set": {"is_read": True, "read_at": datetime.now(timezone.utc)}},
    )

    return result.modified_count
