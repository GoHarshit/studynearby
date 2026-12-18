
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Optional

from app.core.config import settings


logger = logging.getLogger(__name__)

SMTP_TIMEOUT_SECONDS = 20


def transactional_email_configuration_error() -> Optional[str]:
    """
    Validate SMTP configuration before attempting email delivery.
    """

    required = {
        "SUPPORT_SMTP_HOST": settings.support_smtp_host,
        "SUPPORT_SMTP_FROM": settings.support_smtp_from,
    }

    missing = [
        name
        for name, value in required.items()
        if not value or not str(value).strip()
    ]

    if missing:
        return (
            "Registration email is not configured. Missing environment "
            "variables: " + ", ".join(missing)
        )

    if bool(settings.support_smtp_username) != bool(
        settings.support_smtp_password
    ):
        return (
            "SMTP authentication is incomplete. Set both "
            "SUPPORT_SMTP_USERNAME and SUPPORT_SMTP_PASSWORD."
        )

    if not 1 <= settings.support_smtp_port <= 65535:
        return "Invalid SUPPORT_SMTP_PORT. It must be between 1 and 65535."

    sender = parseaddr(settings.support_smtp_from)[1]

    if not sender or "@" not in sender:
        return "SUPPORT_SMTP_FROM must contain a valid sender email address."

    # Gmail SMTP should use encrypted STARTTLS on port 587.
    if (
        settings.support_smtp_host.lower() == "smtp.gmail.com"
        and settings.support_smtp_port == 587
        and not settings.support_smtp_use_tls
    ):
        return "Gmail SMTP on port 587 requires SUPPORT_SMTP_USE_TLS=true."

    return None


def send_transactional_email(
    recipients: list[str],
    subject: str,
    body: str,
) -> bool:
    """
    Send a transactional email using configured SMTP credentials.

    Returns:
        True: SMTP accepted the message for all recipients.
        False: Configuration or delivery failed.
    """

    if not recipients:
        logger.warning("Transactional email skipped: no recipients provided.")
        return False

    config_error = transactional_email_configuration_error()

    if config_error:
        logger.error("Transactional email configuration error: %s", config_error)
        return False

    # Validate recipient addresses.
    valid_recipients = []

    for recipient in recipients:
        if not isinstance(recipient, str):
            logger.warning("Invalid transactional email recipient type.")
            return False

        address = parseaddr(recipient)[1]

        if not address or "@" not in address:
            logger.warning("Invalid transactional email recipient address.")
            return False

        valid_recipients.append(address)

    sender = parseaddr(settings.support_smtp_from)[1]

    # Create email.
    message = EmailMessage()
    message["From"] = sender
    message["To"] = ", ".join(valid_recipients)
    message["Subject"] = subject
    message.set_content(body)

    try:
        logger.info(
            "Connecting to SMTP server %s:%s",
            settings.support_smtp_host,
            settings.support_smtp_port,
        )

        # Connect to SMTP server.
        with smtplib.SMTP(
            host=settings.support_smtp_host,
            port=settings.support_smtp_port,
            timeout=SMTP_TIMEOUT_SECONDS,
        ) as server:

            server.ehlo()

            # Establish encrypted TLS connection.
            if settings.support_smtp_use_tls:
                context = ssl.create_default_context()
                server.starttls(context=context)
                server.ehlo()

            # Authenticate if credentials are configured.
            if settings.support_smtp_username:
                server.login(
                    settings.support_smtp_username,
                    settings.support_smtp_password,
                )

            # Send email.
            refused_recipients = server.send_message(message)

            if refused_recipients:
                logger.error(
                    "SMTP refused %s recipient(s).",
                    len(refused_recipients),
                )
                return False

        logger.info(
            "Transactional email successfully accepted by SMTP server. "
            "Recipient count: %s",
            len(valid_recipients),
        )

        return True

    except smtplib.SMTPAuthenticationError:
        logger.exception(
            "Gmail SMTP authentication failed. Check the username "
            "and Google App Password."
        )
        return False

    except smtplib.SMTPConnectError:
        logger.exception("Could not connect to the SMTP server.")
        return False

    except smtplib.SMTPRecipientsRefused:
        logger.exception("SMTP server refused all email recipients.")
        return False

    except smtplib.SMTPDataError:
        logger.exception("SMTP server rejected the email message.")
        return False

    except smtplib.SMTPException:
        logger.exception("SMTP delivery failed.")
        return False

    except (OSError, ssl.SSLError, TimeoutError):
        logger.exception(
            "SMTP network, TLS, or timeout error. Host=%s, Port=%s",
            settings.support_smtp_host,
            settings.support_smtp_port,
        )
        return False

    except Exception:
        logger.exception("Unexpected error while sending transactional email.")
        return False


def send_support_email(
    recipients: list[str],
    subject: str,
    body: str,
) -> str:
    """
    Send support emails.

    Returns:
        sent
        failed
        not_configured
    """

    if not recipients:
        logger.warning("Support email skipped: no recipients provided.")
        return "failed"

    config_error = transactional_email_configuration_error()

    if config_error:
        logger.warning(
            "Support email is not configured: %s",
            config_error,
        )
        return "not_configured"

    success = send_transactional_email(
        recipients=recipients,
        subject=subject,
        body=body,
    )

    return "sent" if success else "failed"
