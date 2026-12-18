import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings


logger = logging.getLogger(__name__)


def transactional_email_configuration_error() -> str | None:
    if not settings.support_smtp_host or not settings.support_smtp_from:
        return (
            "Registration email is not configured. Set SUPPORT_SMTP_HOST and "
            "SUPPORT_SMTP_FROM in backend/.env."
        )
    if bool(settings.support_smtp_username) != bool(settings.support_smtp_password):
        return (
            "SMTP authentication is incomplete. Set both SUPPORT_SMTP_USERNAME "
            "and SUPPORT_SMTP_PASSWORD, or leave both empty."
        )
    return None


def send_transactional_email(recipients: list[str], subject: str, body: str) -> bool:
    if not recipients or transactional_email_configuration_error():
        return False

    message = EmailMessage()
    message["From"] = settings.support_smtp_from
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)

    try:
        with smtplib.SMTP(
            settings.support_smtp_host, settings.support_smtp_port, timeout=10
        ) as server:
            if settings.support_smtp_use_tls:
                server.starttls(context=ssl.create_default_context())
            if settings.support_smtp_username:
                server.login(
                    settings.support_smtp_username, settings.support_smtp_password
                )
            server.send_message(message)
    except (OSError, smtplib.SMTPException):
        logger.exception("Failed to deliver a StudyNearby email.")
        return False

    return True


def send_support_email(recipients: list[str], subject: str, body: str) -> str:
    if (
        not recipients
        or not settings.support_smtp_host
        or not settings.support_smtp_from
    ):
        logger.warning(
            "Support email is not configured; ticket remains available in the admin inbox."
        )
        return "not_configured"

    return "sent" if send_transactional_email(recipients, subject, body) else "failed"
