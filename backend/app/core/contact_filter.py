import re
import unicodedata


# -----------------------------------------
# CONTACT INFORMATION PATTERNS
# -----------------------------------------

PATTERNS = {
    # Email addresses
    "email": re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
    # Indian mobile numbers
    # Supports +91, spaces and hyphens
    "indian_phone": re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9](?:[\s-]?\d){9}(?!\d)"),
    # International phone numbers
    "international_phone": re.compile(r"(?<!\w)\+(?:[\s-]*\d){8,15}(?!\d)"),
    # Website URLs
    "url": re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE),
    # Social media handles
    "social_handle": re.compile(r"(?<!\w)@[A-Za-z0-9_.]{3,}"),
    # Contact-sharing phrases
    "contact_phrase": re.compile(
        r"\b(?:"
        r"call me|"
        r"text me|"
        r"message me on|"
        r"contact me on|"
        r"dm me|"
        r"send me your number|"
        r"share your number|"
        r"my phone number|"
        r"my mobile number|"
        r"my email|"
        r"my whatsapp|"
        r"whatsapp me|"
        r"telegram me|"
        r"find me on instagram|"
        r"contact me directly"
        r")\b",
        re.IGNORECASE,
    ),
    # Social platform + contact sharing context
    "social_contact": re.compile(
        r"\b(?:"
        r"whatsapp|telegram|instagram|snapchat|"
        r"facebook|discord"
        r")\b.{0,40}\b(?:"
        r"number|id|username|handle|contact|"
        r"message|dm|chat|add me|find me"
        r")\b",
        re.IGNORECASE,
    ),
}


# -----------------------------------------
# NORMALIZE MESSAGE
# -----------------------------------------


def normalize_message(message: str) -> str:
    if not isinstance(message, str):
        return ""

    # Normalize Unicode characters
    message = unicodedata.normalize("NFKC", message)

    # Remove zero-width characters
    message = re.sub(r"[\u200b-\u200f\uFEFF]", "", message)

    return message.strip()


# -----------------------------------------
# DETECT CONTACT INFORMATION
# -----------------------------------------


def contains_contact_info(message: str) -> bool:
    message = normalize_message(message)

    if not message:
        return False

    for pattern in PATTERNS.values():
        if pattern.search(message):
            return True

    return False


# -----------------------------------------
# GET VIOLATION REASON
# -----------------------------------------


def get_contact_violation(message: str):
    message = normalize_message(message)

    if not message:
        return None

    for violation_type, pattern in PATTERNS.items():
        if pattern.search(message):
            return violation_type

    return None


# -----------------------------------------
# VALIDATE CHAT MESSAGE
# -----------------------------------------


def validate_message(message: str) -> bool:
    """
    Returns True if the message is allowed.
    Returns False if contact-sharing information is detected.
    """

    if not isinstance(message, str):
        return False

    if not message.strip():
        return False

    return not contains_contact_info(message)
