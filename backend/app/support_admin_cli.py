import argparse

from app.core.config import settings
from app.db import client, db


def main():
    parser = argparse.ArgumentParser(
        description="Grant or revoke StudyNearby support-admin access."
    )
    parser.add_argument("action", choices=("promote", "revoke"))
    parser.add_argument("email")
    arguments = parser.parse_args()
    email = arguments.email.strip().lower()

    if arguments.action == "promote" and email not in settings.support_admin_email_list:
        parser.error("The email must be included in SUPPORT_ADMIN_EMAILS first.")

    user = db.users.find_one({"email": email})
    if not user:
        parser.error("No registered StudyNearby account exists for this email.")

    is_support_admin = arguments.action == "promote"
    db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"is_support_admin": is_support_admin}},
    )
    print(
        f"Support-admin access {'granted to' if is_support_admin else 'revoked for'} "
        f"{email}."
    )
    client.close()


if __name__ == "__main__":
    main()
