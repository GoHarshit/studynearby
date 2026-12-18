
import json
import logging
import urllib.error
import urllib.request

from app.core.config import settings

logger = logging.getLogger(__name__)

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
BREVO_TIMEOUT_SECONDS = 15


def transactional_email_configuration_error() -> str | None:
    if not settings.brevo_api_key:
        return "BREVO_API_KEY is not configured."

    if not settings.brevo_from_email:
        return "BREVO_FROM_EMAIL is not configured."

    return None


def send_transactional_email(
    recipients: list[str],
    subject: str,
    body: str,
) -> bool:

    config_error = transactional_email_configuration_error()

    if config_error:
        logger.error(config_error)
        return False

    if not recipients:
        logger.error("No email recipients supplied.")
        return False

    payload = {
        "sender": {
            "name": settings.brevo_from_name,
            "email": settings.brevo_from_email,
        },
        "to": [
            {"email": email}
            for email in recipients
        ],
        "subject": subject,
        "textContent": body,
    }

    if settings.brevo_reply_to:
        payload["replyTo"] = {
            "email": settings.brevo_reply_to
        }

    request = urllib.request.Request(
        BREVO_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "accept": "application/json",
            "api-key": settings.brevo_api_key,
            "content-type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=BREVO_TIMEOUT_SECONDS,
        ) as response:
            return 200 <= response.status < 300

    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        logger.error(
            "Brevo email API failed. Status: %s, Response: %s",
            exc.code,
            error_body,
        )
        return False

    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.exception("Could not connect to Brevo email API: %s", exc)
        return False


def send_support_email(
    recipients: list[str],
    subject: str,
    body: str,
) -> str:

    if not recipients:
        return "not_configured"

    if transactional_email_configuration_error():
        return "not_configured"

    return (
        "sent"
        if send_transactional_email(recipients, subject, body)
        else "failed"
    )
