import certifi

from pymongo import MongoClient, ASCENDING, DESCENDING

from app.core.config import settings


# =========================================
# DATABASE CONNECTION
# =========================================

client = MongoClient(
    settings.mongodb_uri,
    tlsCAFile=certifi.where(),
    serverSelectionTimeoutMS=15000,
    connectTimeoutMS=15000,
)

db = client[settings.mongodb_database]


# =========================================
# DATABASE DEPENDENCY
# =========================================


def get_db():
    return db


# =========================================
# DATABASE INDEXES
# =========================================


def ensure_indexes():
    # Email verification challenges and rate-limit records.
    db.email_verifications.create_index([("email", ASCENDING)], unique=True)
    db.email_verifications.create_index([("cleanup_at", ASCENDING)], expireAfterSeconds=0)

    # Users
    db.users.create_index([("email", ASCENDING)], unique=True)

    # Profiles
    db.profiles.create_index([("user_id", ASCENDING)], unique=True)

    # Advertisement browsing
    db.assignment_ads.create_index(
        [("status", ASCENDING), ("city", ASCENDING), ("created_at", DESCENDING)]
    )

    db.assignment_ads.create_index(
        [("student_id", ASCENDING), ("created_at", DESCENDING)]
    )

    db.assignment_ads.create_index(
        [("title", "text"), ("description", "text"), ("category", "text")]
    )

    # Attachments
    db.ad_attachments.create_index([("ad_id", ASCENDING), ("created_at", DESCENDING)])

    # Conversations
    db.conversations.create_index(
        [("ad_id", ASCENDING), ("student_id", ASCENDING), ("helper_id", ASCENDING)],
        unique=True,
    )

    # Messages
    db.messages.create_index(
        [("conversation_id", ASCENDING), ("created_at", ASCENDING)]
    )

    # Deals
    db.deals.create_index([("conversation_id", ASCENDING), ("created_at", DESCENDING)])

    db.deals.create_index([("ad_id", ASCENDING), ("status", ASCENDING)])

    # Orders
    db.marketplace_orders.create_index([("deal_id", ASCENDING)], unique=True)

    db.marketplace_orders.create_index(
        [("student_id", ASCENDING), ("created_at", DESCENDING)]
    )

    db.marketplace_orders.create_index(
        [("helper_id", ASCENDING), ("created_at", DESCENDING)]
    )

    db.marketplace_orders.create_index(
        [("helper_id", ASCENDING), ("helper_rating.created_at", DESCENDING)]
    )

    db.marketplace_orders.create_index(
        [("provider_order_id", ASCENDING)], unique=True, sparse=True
    )

    db.marketplace_orders.create_index(
        [("provider_payment_id", ASCENDING)], unique=True, sparse=True
    )

    db.marketplace_orders.create_index(
        [("provider_transfer_id", ASCENDING)], unique=True, sparse=True
    )

    # Payments
    db.payment_records.create_index(
        [("provider_order_id", ASCENDING)], unique=True, sparse=True
    )

    db.payment_records.create_index(
        [("provider_payment_id", ASCENDING)], unique=True, sparse=True
    )

    # Razorpay accounts
    db.provider_accounts.create_index(
        [("user_id", ASCENDING), ("provider", ASCENDING)], unique=True
    )

    # Financial ledger
    db.ledger_entries.create_index(
        [("order_id", ASCENDING), ("entry_type", ASCENDING), ("reference", ASCENDING)],
        unique=True,
    )

    # Webhook idempotency
    db.webhook_events.create_index([("provider_event_id", ASCENDING)], unique=True)

    # Notifications
    db.notifications.create_index(
        [("user_id", ASCENDING), ("is_read", ASCENDING), ("created_at", DESCENDING)]
    )

    # Support tickets
    db.support_tickets.create_index(
        [("user_id", ASCENDING), ("updated_at", DESCENDING)]
    )
    db.support_tickets.create_index([("status", ASCENDING), ("updated_at", DESCENDING)])

    # Admin audit history
    db.admin_audit_log.create_index(
        [
            ("target_type", ASCENDING),
            ("target_id", ASCENDING),
            ("created_at", DESCENDING),
        ]
    )
    db.admin_audit_log.create_index(
        [("admin_id", ASCENDING), ("created_at", DESCENDING)]
    )

    # Moderation logs
    db.moderation_logs.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)]
    )
