import asyncio
import re
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from bson import ObjectId
from fastapi import HTTPException
from pymongo.errors import PyMongoError
from razorpay.errors import BadRequestError

from app import main as app_main
from app.models.admin import SupportTicketStatusUpdate
from app.models.support import SupportTicketCreate
from app.payments.provider import RazorpayProvider
from app.routers import admin as admin_router
from app.routers import auth, marketplace, payments, payout_onboarding, support
from app.routers import profiles as profiles_router
from app.schemas import (
    EmailOtpRequest,
    EmailOtpVerifyRequest,
    PayoutOnboardingRequest,
    ProfileUpdate,
    RegisterRequest,
)
from app.services import commerce
from app.services.commerce import calculate_order_amounts, record_payment_captured
from app.services.order_disputes import open_order_dispute
from app.services import payout_access
from app.services.payout_access import (
    helper_can_chat,
    helper_can_send_offers,
    helper_payout_is_submitted,
    require_conversation_helper_active,
    require_conversation_helper_submitted,
)


class FakeCollection:
    def __init__(self):
        self.documents = []

    def _matches(self, document, query):
        for key, expected in query.items():
            if key == "$or":
                if not any(self._matches(document, clause) for clause in expected):
                    return False
                continue
            actual = document.get(key)
            if isinstance(expected, dict):
                if "$gt" in expected and not actual > expected["$gt"]:
                    return False
                if "$lt" in expected and not actual < expected["$lt"]:
                    return False
                if "$in" in expected and actual not in expected["$in"]:
                    return False
                if "$ne" in expected and actual == expected["$ne"]:
                    return False
                if "$exists" in expected and (key in document) != expected["$exists"]:
                    return False
            elif actual != expected:
                return False
        return True

    def find_one(self, query):
        return next(
            (doc for doc in self.documents if self._matches(doc, query)), None
        )

    def find(self, query):
        return [doc for doc in self.documents if self._matches(doc, query)]

    def insert_one(self, document):
        document = dict(document)
        document.setdefault("_id", f"id-{len(self.documents) + 1}")
        self.documents.append(document)
        return SimpleNamespace(inserted_id=document["_id"])

    def update_one(self, query, update, upsert=False):
        document = self.find_one(query)
        if not document:
            if upsert:
                document = {
                    key: value
                    for key, value in query.items()
                    if not isinstance(value, dict)
                }
                document["_id"] = f"id-{len(self.documents) + 1}"
                self.documents.append(document)
            else:
                return SimpleNamespace(modified_count=0)
        if not document:
            return SimpleNamespace(modified_count=0)
        for key, value in update.get("$setOnInsert", {}).items():
            document.setdefault(key, value)
        document.update(update.get("$set", {}))
        for key in update.get("$unset", {}):
            document.pop(key, None)
        for key, amount in update.get("$inc", {}).items():
            document[key] = document.get(key, 0) + amount
        for key, value in update.get("$push", {}).items():
            if isinstance(value, dict) and "$each" in value:
                document.setdefault(key, []).extend(value["$each"])
            else:
                document.setdefault(key, []).append(value)
        return SimpleNamespace(modified_count=1)

    def update_many(self, query, update):
        modified_count = 0
        for document in self.documents:
            if not self._matches(document, query):
                continue
            document.update(update.get("$set", {}))
            for key in update.get("$unset", {}):
                document.pop(key, None)
            modified_count += 1
        return SimpleNamespace(modified_count=modified_count)

    def find_one_and_delete(self, query):
        document = self.find_one(query)
        if document:
            self.documents.remove(document)
        return document

    def delete_one(self, query):
        document = self.find_one(query)
        if document:
            self.documents.remove(document)
        return SimpleNamespace(deleted_count=int(document is not None))


class FakeDatabase:
    def __init__(self):
        self.users = FakeCollection()
        self.profiles = FakeCollection()
        self.email_verifications = FakeCollection()
        self.provider_accounts = FakeCollection()
        self.deals = FakeCollection()
        self.conversations = FakeCollection()
        self.assignment_ads = FakeCollection()
        self.marketplace_orders = FakeCollection()
        self.support_tickets = FakeCollection()
        self.admin_audit_log = FakeCollection()
        self.payment_records = FakeCollection()
        self.ledger_entries = FakeCollection()
        self.messages = FakeCollection()
        self.notifications = FakeCollection()


class RegistrationTests(unittest.TestCase):
    def test_helper_profile_saves_and_exposes_experience_availability_and_portfolio(self):
        db = FakeDatabase()
        helper_id = str(ObjectId())
        db.users.insert_one(
            {
                "_id": ObjectId(helper_id),
                "full_name": "Test Helper",
                "role": "helper",
                "city": "Delhi",
                "is_active": True,
            }
        )
        payload = ProfileUpdate(
            bio="Math tutor",
            skills="Algebra",
            experience="Five years of tutoring experience.",
            availability="available_this_week",
            portfolio=[
                {
                    "title": "Sample lesson",
                    "url": "https://example.com/lesson",
                    "description": "A public example.",
                }
            ],
        )

        updated = profiles_router.update_my_profile(
            payload, {"id": helper_id, "role": "helper"}, db
        )
        public = profiles_router.get_helper_profile(helper_id, db)

        self.assertEqual(updated["availability"], "available_this_week")
        self.assertEqual(updated["experience"], "Five years of tutoring experience.")
        self.assertEqual(public["portfolio"][0]["title"], "Sample lesson")

    def test_profile_portfolio_rejects_non_web_urls(self):
        with self.assertRaises(ValueError):
            ProfileUpdate(
                portfolio=[{"title": "Example", "url": "javascript:alert(1)"}]
            )

    def test_missing_smtp_configuration_does_not_consume_otp_rate_limit(self):
        db = FakeDatabase()
        with patch.object(
            auth,
            "transactional_email_configuration_error",
            return_value="Configure SMTP",
        ):
            db.email_verifications.insert_one(
                {"email": "helper@example.com", "send_count": 1}
            )
            with self.assertRaises(HTTPException) as unavailable:
                auth.send_registration_otp(
                    EmailOtpRequest(email="helper@example.com"), db
                )
        self.assertEqual(unavailable.exception.status_code, 503)
        self.assertEqual(db.email_verifications.documents, [])

    def test_registration_code_delivery_failure_fails_closed(self):
        db = FakeDatabase()
        with (
            patch.object(
                auth, "transactional_email_configuration_error", return_value=None
            ),
            patch.object(auth, "send_transactional_email", return_value=False),
        ):
            with self.assertRaises(HTTPException) as unavailable:
                auth.send_registration_otp(
                    EmailOtpRequest(email="helper@example.com"), db
                )
        self.assertEqual(unavailable.exception.status_code, 503)
        self.assertEqual(db.users.documents, [])

    def test_registration_requires_email_verification_and_consumes_code(self):
        db = FakeDatabase()
        request = RegisterRequest(
            full_name="Test Helper",
            email="helper@example.com",
            password="long-password",
            role="helper",
            city="Delhi",
        )
        with self.assertRaises(HTTPException) as not_verified:
            auth.register(request, db)
        self.assertEqual(not_verified.exception.status_code, 400)

        with (
            patch.object(
                auth, "transactional_email_configuration_error", return_value=None
            ),
            patch.object(auth, "send_transactional_email", return_value=True) as send,
        ):
            result = auth.send_registration_otp(
                EmailOtpRequest(email="helper@example.com"), db
            )
        self.assertNotIn(re.search(r"\d{6}", send.call_args.args[2]).group(), str(result))
        code = re.search(r"is (\d{6})\.", send.call_args.args[2]).group(1)

        auth.verify_registration_otp(
            EmailOtpVerifyRequest(email="helper@example.com", code=code), db
        )
        response = auth.register(request, db)
        self.assertEqual(response.user.email, "helper@example.com")
        self.assertTrue(db.users.documents[0]["email_verified"])
        self.assertEqual(db.email_verifications.documents, [])

    def test_registration_code_locks_after_five_incorrect_attempts(self):
        db = FakeDatabase()
        with (
            patch.object(
                auth, "transactional_email_configuration_error", return_value=None
            ),
            patch.object(auth, "send_transactional_email", return_value=True) as send,
        ):
            auth.send_registration_otp(EmailOtpRequest(email="helper@example.com"), db)

        correct_code = re.search(r"is (\d{6})\.", send.call_args.args[2]).group(1)
        wrong_code = f"{(int(correct_code) + 1) % 1_000_000:06d}"
        for _ in range(auth.OTP_MAX_ATTEMPTS):
            with self.assertRaises(HTTPException) as invalid:
                auth.verify_registration_otp(
                    EmailOtpVerifyRequest(
                        email="helper@example.com", code=wrong_code
                    ),
                    db,
                )
            self.assertEqual(invalid.exception.status_code, 400)

        with self.assertRaises(HTTPException) as locked:
            auth.verify_registration_otp(
                EmailOtpVerifyRequest(email="helper@example.com", code=wrong_code),
                db,
            )
        self.assertEqual(locked.exception.status_code, 429)


class PayoutTests(unittest.TestCase):
    def test_helper_can_send_offer_above_student_budget(self):
        db = FakeDatabase()
        conversation_id = ObjectId()
        ad_id = ObjectId()
        conversation = {
            "_id": conversation_id,
            "status": "active",
            "ad_id": str(ad_id),
            "student_id": "student-1",
            "helper_id": "helper-1",
        }
        db.assignment_ads.insert_one(
            {"_id": ad_id, "status": "open", "budget_max_paise": 40_000}
        )

        with (
            patch.object(
                marketplace, "get_conversation_or_404", return_value=conversation
            ),
            patch.object(marketplace, "require_helper_payout_onboarding"),
            patch.object(
                marketplace,
                "create_notification",
                return_value={"id": "notification-1"},
            ),
            patch.object(marketplace.manager, "broadcast", new_callable=AsyncMock),
            patch.object(marketplace.manager, "send_to_user", new_callable=AsyncMock),
        ):
            result = asyncio.run(
                marketplace.create_offer(
                    str(conversation_id),
                    marketplace.DealCreate(
                        amount_paise=50_000, scope="Complete assignment work"
                    ),
                    {"id": "helper-1", "role": "helper", "full_name": "Helper"},
                    db,
                )
            )

        self.assertEqual(result["deal"]["amount_paise"], 50_000)

    def test_helper_can_counter_above_student_budget(self):
        db = FakeDatabase()
        conversation_id = ObjectId()
        ad_id = ObjectId()
        deal_id = ObjectId()
        conversation = {
            "_id": conversation_id,
            "status": "active",
            "ad_id": str(ad_id),
            "student_id": "student-1",
            "helper_id": "helper-1",
        }
        db.deals.insert_one(
            {
                "_id": deal_id,
                "status": "pending",
                "sender_id": "student-1",
                "receiver_id": "helper-1",
                "conversation_id": str(conversation_id),
                "ad_id": str(ad_id),
            }
        )
        db.assignment_ads.insert_one(
            {"_id": ad_id, "status": "open", "budget_max_paise": 40_000}
        )

        with (
            patch.object(
                marketplace, "get_conversation_or_404", return_value=conversation
            ),
            patch.object(marketplace, "require_helper_payout_onboarding"),
            patch.object(
                marketplace,
                "create_notification",
                return_value={"id": "notification-1"},
            ),
            patch.object(marketplace.manager, "broadcast", new_callable=AsyncMock),
            patch.object(marketplace.manager, "send_to_user", new_callable=AsyncMock),
        ):
            result = asyncio.run(
                marketplace.counter_offer(
                    str(deal_id),
                    marketplace.DealCounter(
                        amount_paise=50_000, scope="Complete assignment work"
                    ),
                    {"id": "helper-1", "role": "helper", "full_name": "Helper"},
                    db,
                )
            )

        self.assertEqual(result["deal"]["amount_paise"], 50_000)

    def test_student_cannot_send_offer_above_selected_budget(self):
        db = FakeDatabase()
        conversation_id = ObjectId()
        ad_id = ObjectId()
        conversation = {
            "_id": conversation_id,
            "status": "active",
            "ad_id": str(ad_id),
            "student_id": "student-1",
            "helper_id": "helper-1",
        }
        db.assignment_ads.insert_one(
            {"_id": ad_id, "status": "open", "budget_max_paise": 40_000}
        )

        with (
            patch.object(
                marketplace, "get_conversation_or_404", return_value=conversation
            ),
            patch.object(marketplace, "require_helper_payout_onboarding"),
        ):
            with self.assertRaises(HTTPException) as failure:
                asyncio.run(
                    marketplace.create_offer(
                        str(conversation_id),
                        marketplace.DealCreate(
                            amount_paise=50_000, scope="Complete assignment work"
                        ),
                        {"id": "student-1", "role": "student", "full_name": "Student"},
                        db,
                    )
                )

        self.assertEqual(failure.exception.status_code, 400)

    def test_student_can_rate_completed_project_once_and_lateness_is_recorded(self):
        db = FakeDatabase()
        order_id = "order-1"
        deadline = datetime(2026, 12, 1, tzinfo=timezone.utc)
        db.marketplace_orders.insert_one(
            {
                "_id": order_id,
                "student_id": "student-1",
                "helper_id": "helper-1",
                "status": "completed",
                "deadline": deadline,
                "delivered_at": deadline + timedelta(days=2),
            }
        )
        student = {"id": "student-1", "role": "student"}
        payload = marketplace.HelperRatingCreate(
            score=2, comment="Work was late and needed improvement."
        )

        result = marketplace.rate_helper(order_id, payload, student, db)

        self.assertEqual(result["rating"]["score"], 2)
        self.assertTrue(result["rating"]["late_delivery"])
        self.assertEqual(result["rating"]["delay_days"], 2)
        self.assertEqual(
            db.marketplace_orders.find_one({"_id": order_id})["helper_rating"][
                "comment"
            ],
            "Work was late and needed improvement.",
        )
        with self.assertRaises(HTTPException) as duplicate:
            marketplace.rate_helper(order_id, payload, student, db)
        self.assertEqual(duplicate.exception.status_code, 409)

    def test_student_cannot_rate_before_project_completion(self):
        db = FakeDatabase()
        db.marketplace_orders.insert_one(
            {
                "_id": "order-1",
                "student_id": "student-1",
                "helper_id": "helper-1",
                "status": "submitted",
            }
        )

        with self.assertRaises(HTTPException) as incomplete:
            marketplace.rate_helper(
                "order-1",
                marketplace.HelperRatingCreate(score=5),
                {"id": "student-1", "role": "student"},
                db,
            )

        self.assertEqual(incomplete.exception.status_code, 409)

    def test_public_helper_profile_shows_average_and_recent_reviews(self):
        db = FakeDatabase()
        helper_id = ObjectId()
        db.users.insert_one(
            {
                "_id": helper_id,
                "full_name": "Test Helper",
                "role": "helper",
                "city": "Delhi",
                "is_active": True,
            }
        )
        db.profiles.insert_one(
            {"user_id": str(helper_id), "bio": "Experienced tutor"}
        )
        db.marketplace_orders.insert_one(
            {
                "helper_id": str(helper_id),
                "helper_rating": {
                    "score": 5,
                    "comment": "Excellent work",
                    "created_at": datetime(2026, 12, 2, tzinfo=timezone.utc),
                    "late_delivery": False,
                },
            }
        )
        db.marketplace_orders.insert_one(
            {
                "helper_id": str(helper_id),
                "helper_rating": {
                    "score": 3,
                    "comment": "Could improve",
                    "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
                    "late_delivery": True,
                },
            }
        )

        profile = profiles_router.get_helper_profile(str(helper_id), db)

        self.assertEqual(profile["rating_average"], 4)
        self.assertEqual(profile["rating_count"], 2)
        self.assertEqual(profile["reviews"][0]["comment"], "Excellent work")
        self.assertTrue(profile["reviews"][1]["late_delivery"])

    def test_mock_mode_allows_contact_and_offers_without_route_setup(self):
        with patch.object(payout_onboarding.settings, "payment_provider", "mock"):
            result = payout_onboarding.payout_onboarding_status(
                {"role": "helper"}, FakeDatabase()
            )
        self.assertEqual(result["status"], "mock_mode")
        self.assertTrue(result["can_chat"])
        self.assertTrue(result["can_send_offers"])
        self.assertIn("do not move real money", result["message"])

    def test_razorpay_test_mode_allows_chat_and_offers_without_route_onboarding(self):
        helper = {"id": "helper-1", "role": "helper"}
        conversation = {"helper_id": helper["id"]}
        db = FakeDatabase()
        with (
            patch.object(payout_access.settings, "payment_provider", "razorpay"),
            patch.object(payout_access.settings, "razorpay_key_id", "rzp_test_example"),
            patch.object(payout_access.settings, "razorpay_key_secret", "test_secret"),
        ):
            self.assertTrue(payout_access.settings.razorpay_test_mode)
            self.assertTrue(helper_can_chat(helper["id"], db))
            self.assertTrue(helper_can_send_offers(helper["id"], db))
            require_conversation_helper_submitted(conversation, db)
            require_conversation_helper_active(conversation, db)
            marketplace.require_helper_payout_onboarding(helper, db)

            status = payout_onboarding.payout_onboarding_status(helper, db)

        self.assertEqual(status["status"], "test_mode")
        self.assertTrue(status["can_chat"])
        self.assertTrue(status["can_send_offers"])
        self.assertIn("Test Mode dashboard", status["message"])

    def test_payout_setup_explains_missing_razorpay_credentials(self):
        with (
            patch.object(payout_onboarding.settings, "payment_provider", "razorpay"),
            patch.object(payout_onboarding.settings, "razorpay_key_id", ""),
            patch.object(payout_onboarding.settings, "razorpay_key_secret", ""),
        ):
            result = payout_onboarding.payout_onboarding_status(
                {"role": "helper"}, FakeDatabase()
            )
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("credentials are missing", result["message"])

    def test_payout_form_is_available_when_razorpay_is_configured(self):
        with (
            patch.object(payout_onboarding.settings, "payment_provider", "razorpay"),
            patch.object(payout_onboarding.settings, "razorpay_key_id", "test_key"),
            patch.object(
                payout_onboarding.settings, "razorpay_key_secret", "test_secret"
            ),
            patch.object(payout_onboarding, "get_provider", return_value=Mock()),
        ):
            result = payout_onboarding.payout_onboarding_status(
                {"id": "helper-1", "role": "helper"}, FakeDatabase()
            )
        self.assertEqual(result["status"], "not_started")

    def test_onboarding_error_is_diagnostic_and_redacts_submitted_details(self):
        payload = PayoutOnboardingRequest(
            pan="ABCDE1234F",
            phone="+919876543210",
            beneficiary_name="Helper Person",
            account_number="1234567890",
            ifsc="HDFC0000317",
            terms_accepted=True,
        )
        provider = Mock()
        provider.create_linked_account.side_effect = BadRequestError(
            "Invalid bank details for account 1234567890 and PAN ABCDE1234F"
        )

        with (
            patch.object(payout_onboarding.settings, "payment_provider", "razorpay"),
            patch.object(
                payout_onboarding, "_configured_provider", return_value=provider
            ),
        ):
            with self.assertRaises(HTTPException) as failure:
                payout_onboarding.submit_payout_onboarding(
                    payload,
                    {
                        "id": "helper-1",
                        "role": "helper",
                        "email": "helper@example.com",
                    },
                    FakeDatabase(),
                )

        self.assertEqual(failure.exception.status_code, 502)
        self.assertIn("Invalid bank details", failure.exception.detail)
        self.assertNotIn(payload.account_number, failure.exception.detail)
        self.assertNotIn(payload.pan, failure.exception.detail)

    def test_payment_config_does_not_advertise_unconfigured_razorpay(self):
        with (
            patch.object(payments.settings, "payment_provider", "razorpay"),
            patch.object(payments.settings, "razorpay_key_id", ""),
            patch.object(payments.settings, "razorpay_key_secret", ""),
        ):
            result = payments.payment_config()
        self.assertFalse(result["available"])
        self.assertIsNone(result["razorpay_key_id"])

    def test_helpers_cannot_offer_before_payout_onboarding_activates(self):
        db = FakeDatabase()
        helper = {"id": "helper-1", "role": "helper"}
        with (
            patch.object(payout_access.settings, "payment_provider", "razorpay"),
            patch.object(payout_access.settings, "razorpay_key_id", "rzp_live_example"),
        ):
            with self.assertRaises(HTTPException) as blocked:
                marketplace.require_helper_payout_onboarding(helper, db)
            self.assertEqual(blocked.exception.status_code, 403)

            db.provider_accounts.insert_one(
                {
                    "user_id": helper["id"],
                    "provider": "razorpay",
                    "onboarding_status": "activated",
                }
            )
            marketplace.require_helper_payout_onboarding(helper, db)

    def test_chat_remains_blocked_until_helper_payout_is_active(self):
        db = FakeDatabase()
        conversation = {"helper_id": "helper-1"}
        with (
            patch.object(payout_access.settings, "payment_provider", "razorpay"),
            patch.object(payout_access.settings, "razorpay_key_id", "rzp_live_example"),
        ):
            with self.assertRaises(HTTPException) as blocked:
                require_conversation_helper_submitted(conversation, db)
            self.assertEqual(blocked.exception.status_code, 403)

            db.provider_accounts.insert_one(
                {
                    "user_id": conversation["helper_id"],
                    "provider": "razorpay",
                    "onboarding_status": "activated",
                }
            )
            require_conversation_helper_submitted(conversation, db)
            require_conversation_helper_active(conversation, db)

    def test_chat_is_allowed_after_route_accepts_details_but_offers_stay_locked(self):
        db = FakeDatabase()
        conversation = {"helper_id": "helper-1"}
        helper = {"id": "helper-1", "role": "helper"}
        db.provider_accounts.insert_one(
            {
                "user_id": helper["id"],
                "provider": "razorpay",
                "provider_account_id": "acc_test",
                "onboarding_status": "pending",
            }
        )

        with (
            patch.object(payout_access.settings, "payment_provider", "razorpay"),
            patch.object(payout_access.settings, "razorpay_key_id", "rzp_live_example"),
        ):
            self.assertTrue(helper_payout_is_submitted(helper["id"], db))
            require_conversation_helper_submitted(conversation, db)
            with self.assertRaises(HTTPException) as offer_blocked:
                marketplace.require_helper_payout_onboarding(helper, db)
            self.assertEqual(offer_blocked.exception.status_code, 403)

    def test_mock_mode_allows_helper_chat_and_offers_without_payout_details(self):
        helper = {"id": "helper-1", "role": "helper"}
        conversation = {"helper_id": helper["id"]}
        with patch.object(payout_access.settings, "payment_provider", "mock"):
            self.assertTrue(helper_can_chat(helper["id"], FakeDatabase()))
            self.assertTrue(helper_can_send_offers(helper["id"], FakeDatabase()))
            require_conversation_helper_submitted(conversation, FakeDatabase())
            require_conversation_helper_active(conversation, FakeDatabase())
            marketplace.require_helper_payout_onboarding(helper, FakeDatabase())

    def test_two_percent_commission_and_held_helper_transfer(self):
        with patch("app.services.commerce.settings.commission_rate_percent", 2):
            amounts = calculate_order_amounts(10_000)
        self.assertEqual(amounts["commission_paise"], 200)
        self.assertEqual(amounts["helper_payout_paise"], 9_800)

        provider = RazorpayProvider.__new__(RazorpayProvider)
        provider.client = Mock()
        provider.client.payment.transfer.return_value = {
            "items": [{"id": "trf_test", "on_hold": True}]
        }
        transfer = provider.create_held_transfer(
            "pay_test", "acc_test", amounts["helper_payout_paise"], "order_test"
        )

        self.assertEqual(transfer["id"], "trf_test")
        request = provider.client.payment.transfer.call_args.args[1]["transfers"][0]
        self.assertEqual(request["amount"], 9_800)
        self.assertTrue(request["on_hold"])
        self.assertEqual(request["notes"]["order_id"], "order_test")

    def test_captured_payment_moves_order_to_paid_and_records_ledger(self):
        db = FakeDatabase()
        db.marketplace_orders.insert_one(
            {
                "_id": "order-1",
                "provider_order_id": "provider-order-1",
                "status": "awaiting_payment",
                "payment_status": "created",
                "amount_paise": 30_000,
            }
        )

        with patch.object(commerce.settings, "commission_rate_percent", 2):
            order = record_payment_captured(
                db,
                "order-1",
                "payment-1",
                "provider-order-1",
                "mock",
            )

        self.assertEqual(order["status"], "paid")
        self.assertEqual(order["payment_status"], "captured")
        self.assertEqual(order["payout_status"], "held")
        self.assertEqual(order["commission_paise"], 600)
        self.assertEqual(order["helper_payout_paise"], 29_400)
        self.assertEqual(
            order["progress_history"][-1]["stage"], "payment_received"
        )
        self.assertEqual(len(db.payment_records.documents), 1)
        self.assertEqual(len(db.ledger_entries.documents), 3)

    def test_razorpay_test_offer_can_be_accepted_and_payment_recorded_without_route(self):
        db = FakeDatabase()
        deal_id = ObjectId()
        ad_id = ObjectId()
        conversation_id = ObjectId()
        db.deals.insert_one(
            {
                "_id": deal_id,
                "status": "pending",
                "sender_id": "helper-1",
                "receiver_id": "student-1",
                "conversation_id": str(conversation_id),
                "ad_id": str(ad_id),
                "amount_paise": 30_000,
            }
        )
        db.conversations.insert_one(
            {
                "_id": conversation_id,
                "status": "active",
                "ad_id": str(ad_id),
                "student_id": "student-1",
                "helper_id": "helper-1",
            }
        )
        db.assignment_ads.insert_one(
            {"_id": ad_id, "status": "open", "budget_max_paise": 40_000}
        )
        provider = Mock()
        provider.name = "razorpay"
        provider.create_order.return_value = {"id": "order_test_1"}

        with (
            patch.object(marketplace.settings, "payment_provider", "razorpay"),
            patch.object(marketplace.settings, "razorpay_key_id", "rzp_test_example"),
            patch.object(marketplace.settings, "razorpay_key_secret", "test_secret"),
            patch.object(marketplace, "get_provider", return_value=provider),
            patch.object(marketplace, "create_notification", return_value={"id": "n1"}),
        ):
            accepted = marketplace.accept_deal(
                str(deal_id), {"id": "student-1", "role": "student"}, db
            )
            order_id = accepted["order"]["id"]
            captured = record_payment_captured(
                db,
                order_id,
                "pay_test_1",
                "order_test_1",
                "razorpay",
            )

        self.assertEqual(accepted["checkout"]["provider"], "razorpay")
        self.assertEqual(captured["status"], "paid")
        self.assertEqual(captured["payment_status"], "captured")
        self.assertEqual(captured["payout_status"], "not_ready")
        self.assertNotIn("provider_transfer_id", captured)
        self.assertEqual(db.payment_records.documents[-1]["provider"], "razorpay")

    def test_razorpay_checkout_replaces_an_unpaid_mock_provider_order(self):
        db = FakeDatabase()
        db.marketplace_orders.insert_one(
            {
                "_id": "order-1",
                "student_id": "student-1",
                "status": "awaiting_payment",
                "payment_status": "created",
                "amount_paise": 30_000,
                "provider_order_id": "mock_order_old",
                "payment_provider": "mock",
            }
        )
        provider = Mock()
        provider.name = "razorpay"
        provider.create_order.return_value = {"id": "order_test_new"}

        with (
            patch.object(payments, "get_db", return_value=db),
            patch.object(payments, "get_provider", return_value=provider),
        ):
            checkout = payments.create_checkout(
                "order-1", {"id": "student-1", "role": "student"}
            )

        self.assertEqual(checkout["provider"], "razorpay")
        self.assertEqual(checkout["order_id"], "order_test_new")
        updated = db.marketplace_orders.find_one({"_id": "order-1"})
        self.assertEqual(updated["provider_order_id"], "order_test_new")
        self.assertEqual(updated["payment_provider"], "razorpay")

    def test_delivery_submission_requires_upload_and_marks_order_submitted(self):
        db = FakeDatabase()
        db.marketplace_orders.insert_one(
            {
                "_id": "order-1",
                "ad_id": "ad-1",
                "deal_id": "deal-1",
                "conversation_id": "conversation-1",
                "student_id": "student-1",
                "helper_id": "helper-1",
                "status": "paid",
                "payment_status": "captured",
                "payout_status": "held",
                "amount_paise": 30_000,
                "commission_paise": 3_000,
                "helper_payout_paise": 27_000,
                "created_at": "created",
            }
        )
        stored_file = {
            "original_name": "completed-work.pdf",
            "storage_path": "private/order-delivery.pdf",
            "content_type": "application/pdf",
        }
        with (
            patch.object(marketplace, "validate_private_upload", return_value=128),
            patch.object(marketplace, "upload_private_file", return_value=stored_file),
            patch.object(marketplace, "create_notification"),
        ):
            result = marketplace.mark_delivered(
                "order-1",
                object(),
                {"id": "helper-1", "role": "helper"},
                db,
            )

        self.assertEqual(result["status"], "submitted")
        self.assertEqual(
            result["delivery_attachment"]["filename"], "completed-work.pdf"
        )
        self.assertEqual(result["delivery_attachment"]["size"], 128)
        self.assertEqual(
            result["progress_history"][-1]["stage"], "work_submitted"
        )

    def test_helper_can_start_paid_order_and_post_progress_update(self):
        db = FakeDatabase()
        db.marketplace_orders.insert_one(
            {
                "_id": "order-1",
                "ad_id": "ad-1",
                "deal_id": "deal-1",
                "conversation_id": "conversation-1",
                "student_id": "student-1",
                "helper_id": "helper-1",
                "amount_paise": 30_000,
                "commission_paise": 3_000,
                "helper_payout_paise": 27_000,
                "status": "paid",
                "payment_status": "captured",
                "payout_status": "held",
                "created_at": datetime.now(timezone.utc),
            }
        )
        helper = {"id": "helper-1", "role": "helper"}

        started = marketplace.start_order_work("order-1", helper, db)
        updated = marketplace.add_order_progress(
            "order-1",
            marketplace.OrderProgressCreate(note="Draft outline is ready."),
            helper,
            db,
        )

        self.assertEqual(started["status"], "in_progress")
        self.assertEqual(
            updated["progress_history"][-1]["stage"], "progress_update"
        )
        self.assertEqual(
            updated["progress_history"][-1]["note"], "Draft outline is ready."
        )
        self.assertEqual(len(db.notifications.documents), 2)

    def test_order_progress_updates_require_started_order(self):
        db = FakeDatabase()
        db.marketplace_orders.insert_one(
            {
                "_id": "order-1",
                "helper_id": "helper-1",
                "status": "paid",
                "payment_status": "captured",
            }
        )

        with self.assertRaises(HTTPException) as blocked:
            marketplace.add_order_progress(
                "order-1",
                marketplace.OrderProgressCreate(note="Work is underway."),
                {"id": "helper-1", "role": "helper"},
                db,
            )

        self.assertEqual(blocked.exception.status_code, 409)

    def test_student_confirmation_completes_order_and_records_progress(self):
        db = FakeDatabase()
        db.marketplace_orders.insert_one(
            {
                "_id": "order-1",
                "ad_id": "ad-1",
                "deal_id": "deal-1",
                "conversation_id": "conversation-1",
                "student_id": "student-1",
                "helper_id": "helper-1",
                "amount_paise": 30_000,
                "commission_paise": 3_000,
                "helper_payout_paise": 27_000,
                "status": "submitted",
                "payment_status": "captured",
                "payout_status": "held",
                "created_at": datetime.now(timezone.utc),
            }
        )

        with patch.object(marketplace.settings, "payment_provider", "mock"):
            result = marketplace.confirm_completion(
                "order-1", {"id": "student-1", "role": "student"}, db
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(
            [event["stage"] for event in result["progress_history"][-2:]],
            ["student_confirmed", "completed"],
        )

    def test_release_transfer_is_confirmed_and_idempotent(self):
        provider = RazorpayProvider.__new__(RazorpayProvider)
        provider.client = Mock()
        provider.client.transfer.fetch.side_effect = [
            {"id": "trf_test", "on_hold": True},
            {"id": "trf_test", "on_hold": False},
        ]

        released = provider.release_transfer("trf_test")
        self.assertFalse(released["on_hold"])
        provider.client.transfer.edit.assert_called_once_with(
            "trf_test", {"on_hold": False}
        )

        provider.client.transfer.fetch.side_effect = None
        provider.client.transfer.fetch.return_value = {
            "id": "trf_test",
            "on_hold": False,
        }
        provider.release_transfer("trf_test")
        provider.client.transfer.edit.assert_called_once()

    def test_onboarding_status_stores_provider_id_but_not_bank_or_pan(self):
        db = FakeDatabase()
        account = {
            "id": "acc_test",
            "status": "created",
            "legal_info": {"pan": "ABCDE1234F"},
            "product_config": {
                "activation_status": "activated",
                "active_configuration": {
                    "settlement_accounts": [
                        {
                            "active": True,
                            "verification_status": "verified",
                            "bank_account": {"account_number": "1234567890"},
                        }
                    ]
                },
            },
        }

        status = payout_onboarding._save_status(db, "helper-1", account)
        saved = db.provider_accounts.documents[0]
        self.assertEqual(status["status"], "activated")
        self.assertTrue(status["can_chat"])
        self.assertTrue(status["can_send_offers"])
        self.assertEqual(saved["provider_account_id"], "acc_test")
        self.assertNotIn("legal_info", saved)
        self.assertNotIn("bank_account", saved)
        self.assertNotIn("ABCDE1234F", repr(saved))
        self.assertNotIn("1234567890", repr(saved))

    def test_pending_route_onboarding_enables_chat_but_not_offers(self):
        db = FakeDatabase()
        account = {
            "id": "acc_test",
            "status": "created",
            "product_config": {
                "activation_status": "pending",
                "active_configuration": {
                    "settlement_accounts": [
                        {
                            "active": True,
                            "verification_status": "pending",
                        }
                    ]
                },
            },
        }

        status = payout_onboarding._save_status(db, "helper-1", account)

        self.assertEqual(status["status"], "pending")
        self.assertTrue(status["can_chat"])
        self.assertFalse(status["can_send_offers"])

    def test_dispute_ticket_pauses_payout_until_admin_resolves_it(self):
        db = FakeDatabase()
        deal_id = ObjectId()
        order = {
            "_id": "order-1",
            "deal_id": str(deal_id),
            "student_id": "student-1",
            "helper_id": "helper-1",
            "status": "submitted",
            "payment_status": "captured",
            "payout_status": "held",
        }
        db.deals.insert_one(
            {
                "_id": deal_id,
                "sender_id": "helper-1",
                "receiver_id": "student-1",
            }
        )
        db.marketplace_orders.insert_one(order)

        with patch.object(support, "send_support_email", return_value="sent"):
            ticket = support.create_support_ticket(
                SupportTicketCreate(
                    category="dispute",
                    subject="Assignment has a serious issue",
                    description="The submitted assignment does not match our agreement.",
                    deal_id=str(deal_id),
                ),
                {
                    "id": "student-1",
                    "role": "student",
                    "full_name": "Test Student",
                },
                db,
            )

        disputed_order = db.marketplace_orders.find_one({"_id": "order-1"})
        self.assertEqual(disputed_order["dispute_status"], "open")
        self.assertEqual(disputed_order["dispute_ticket_id"], ticket["id"])
        with self.assertRaises(HTTPException) as payout_blocked:
            marketplace.confirm_completion(
                "order-1", {"id": "student-1", "role": "student"}, db
            )
        self.assertEqual(payout_blocked.exception.status_code, 409)

        admin_router.update_admin_ticket(
            ticket["id"],
            SupportTicketStatusUpdate(status="resolved"),
            {"id": "admin-1"},
            db,
        )
        resolved_order = db.marketplace_orders.find_one({"_id": "order-1"})
        self.assertEqual(resolved_order["dispute_status"], "resolved")
        db.marketplace_orders.update_one(
            {"_id": "order-1"}, {"$set": {"payout_status": "released"}}
        )
        with self.assertRaises(HTTPException) as reopen_blocked:
            admin_router.update_admin_ticket(
                ticket["id"],
                SupportTicketStatusUpdate(status="open"),
                {"id": "admin-1"},
                db,
            )
        self.assertEqual(reopen_blocked.exception.status_code, 409)
        self.assertEqual(
            db.support_tickets.find_one({"_id": ObjectId(ticket["id"])})["status"],
            "resolved",
        )

    def test_site_change_suggestion_is_saved_as_support_case_without_deal(self):
        db = FakeDatabase()
        requester = {
            "id": "student-1",
            "role": "student",
            "full_name": "Test Student",
        }
        payload = SupportTicketCreate(
            category="feature_request",
            subject="Add request progress filters",
            description="Please let students filter requests by their current progress.",
        )

        with patch.object(support, "send_support_email", return_value="sent") as send:
            ticket = support.create_support_ticket(payload, requester, db)

        self.assertEqual(ticket["category"], "feature_request")
        self.assertIsNone(ticket["deal_id"])
        self.assertEqual(ticket["status"], "open")
        self.assertIn("Category: feature_request", send.call_args.args[2])

    def test_payout_form_normalizes_identifiers_and_requires_consent(self):
        payload = PayoutOnboardingRequest(
            pan="abcde1234f",
            phone="+919876543210",
            beneficiary_name="Helper Person",
            account_number="1234567890",
            ifsc="hdfc0000317",
            terms_accepted=True,
        )
        self.assertEqual(payload.pan, "ABCDE1234F")
        self.assertEqual(payload.ifsc, "HDFC0000317")

        with self.assertRaises(ValueError):
            PayoutOnboardingRequest(
                pan="ABCDE1234F",
                phone="+919876543210",
                beneficiary_name="Helper Person",
                account_number="1234567890",
                ifsc="HDFC0000317",
                terms_accepted=False,
            )


class HealthCheckTests(unittest.TestCase):
    def test_health_checks_database_connection(self):
        with patch(
            "pymongo.database.Database.command", return_value={"ok": 1}
        ) as ping:
            response = app_main.health()

        ping.assert_called_once()
        self.assertEqual(response["status"], "ok")

    def test_health_reports_database_unavailable(self):
        with patch(
            "pymongo.database.Database.command",
            side_effect=PyMongoError("database unavailable"),
        ):
            with self.assertRaises(HTTPException) as unavailable:
                app_main.health()

        self.assertEqual(unavailable.exception.status_code, 503)
        self.assertEqual(unavailable.exception.detail, "MongoDB is unavailable")


if __name__ == "__main__":
    unittest.main()
