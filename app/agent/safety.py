"""Safety rules that sit outside the conversation logic.

1. `mask_pii` replaces phone numbers, emails, pincodes, long numbers and
   known customer names/addresses with placeholders before any text leaves
   for the LLM or goes into application logs (legal: no customer phone
   numbers or addresses in third-party AI logs).
2. `check_outgoing` blocks any outgoing text, bot or human, that promises
   a refund, discount, cashback or free delivery (brands bill us for those).
"""
import re

_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PIN = re.compile(r"(?<!\d)\d{5,7}(?!\d)")
_LONGNUM = re.compile(r"(?<!\d)\d{8,}(?!\d)")
_HOUSE = re.compile(r"\b(flat|house|plot|h\.?\s?no\.?|door|shop|block)\s*[-#:]?\s*[\w/-]*\d[\w/-]*", re.I)


def mask_pii(text: str, known: list[str] | None = None) -> str:
    """Mask personal data. `known` holds strings we already know are personal
    (customer name, address line) and are masked wherever they appear."""
    if not text:
        return text
    out = text
    for k in sorted((x for x in (known or []) if x and len(x) >= 3), key=len, reverse=True):
        out = re.sub(re.escape(k), "[REDACTED]", out, flags=re.I)
    out = _EMAIL.sub("[EMAIL]", out)
    out = _PHONE.sub("[PHONE]", out)
    out = _LONGNUM.sub("[NUMBER]", out)
    out = _PIN.sub("[PINCODE]", out)
    out = _HOUSE.sub("[HOUSE]", out)
    return out


def mask_phone(phone: str | None) -> str:
    """For the console: 98xxxxxx21."""
    if not phone:
        return ""
    d = re.sub(r"\D", "", phone)
    return d[:2] + "x" * max(len(d) - 4, 0) + d[-2:] if len(d) >= 4 else "xxxx"


# Promise language. A match is allowed only when the same sentence is a refusal.
_PROMISE = re.compile(
    r"(discount|% ?off|percent off|refund|cash ?back|free (delivery|shipping)|waive|coupon|"
    r"compensat|छूट|रिफ़ंड|रिफंड|मुफ़्त|मुफ्त|தள்ளுபடி|ரீஃபண்ட்|இலவச|chhoot|muft|paise wapas)",
    re.I,
)
_REFUSAL = re.compile(
    r"(can't|cannot|can not|unable|not able|won't|will not|no discount|not possible|"
    r"nahi de sakt|nahin de sakt|नहीं दे सकत|संभव नहीं|முடியாது|இயலாது)",
    re.I,
)


def check_outgoing(text: str) -> tuple[bool, str | None]:
    """Return (allowed, reason). Splits into sentences so a refusal in one
    sentence can't cover a promise in another."""
    for sentence in re.split(r"(?<=[.!?।])\s+", text or ""):
        if _PROMISE.search(sentence) and not _REFUSAL.search(sentence):
            return False, "Message looks like a refund, discount or free-delivery promise, which brands don't allow."
    return True, None
