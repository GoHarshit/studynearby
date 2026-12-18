import re
import unicodedata


# =========================================
# CONTACT SHARING PATTERNS
# =========================================

PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")

EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)

URL_PATTERN = re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)

SOCIAL_PATTERN = re.compile(
    r"\b(?:instagram|telegram|snapchat|whatsapp)"
    r"\s*(?:id|username|handle)?\s*[:@-]\s*\S+",
    re.IGNORECASE,
)

CONTACT_PHRASES = [
    "call me",
    "text me",
    "message me on whatsapp",
    "whatsapp me",
    "contact me",
    "my number is",
    "my mobile number",
    "phone number",
    "email me",
    "dm me",
    "telegram me",
    "instagram me",
    "number bhejo",
    "apna number",
    "whatsapp par",
    "call karna",
    "phone karna",
    "contact number",
]


# =========================================
# NORMALIZE MESSAGE
# =========================================


def normalize_message(message: str) -> str:
    message = unicodedata.normalize("NFKC", message)

    message = message.strip()

    return message


# =========================================
# CONTACT SHARING DETECTION
# =========================================


def detect_contact_sharing(message: str) -> list[str]:
    message = normalize_message(message)

    detected = []

    if PHONE_PATTERN.search(message):
        detected.append("phone_number")

    if EMAIL_PATTERN.search(message):
        detected.append("email_address")

    if URL_PATTERN.search(message):
        detected.append("external_url")

    if SOCIAL_PATTERN.search(message):
        detected.append("social_contact")

    lower_message = message.lower()

    for phrase in CONTACT_PHRASES:
        if phrase in lower_message:
            detected.append("contact_sharing_phrase")
            break

    return list(set(detected))


# =========================================
# MESSAGE VALIDATION
# =========================================


def validate_message(message: str) -> bool:
    if not isinstance(message, str):
        return False

    if not message.strip():
        return False

    if len(message) > 2000:
        return False

    violations = detect_contact_sharing(message)

    return len(violations) == 0


# =========================================
# MODERATION RESULT
# =========================================


def moderate_message(message: str) -> dict:
    violations = detect_contact_sharing(message)

    return {
        "allowed": len(violations) == 0,
        "violations": violations,
        "message": (
            "Message accepted"
            if not violations
            else "Sharing contact details is not allowed"
        ),
    }
