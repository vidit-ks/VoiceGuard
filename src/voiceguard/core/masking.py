from __future__ import annotations

import hashlib
import re

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-(\d{4})\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[ -]?){3}\d{1,4}(?!\d)")
_AADHAAR_RE = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
_SECRET_CODE_RE = re.compile(r"\b(cvv|cvc|security code|pin|otp)(\s*(?:is|:)?\s*)(\d{3,6})\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?<!\d)(\+?\d[\d\s-]{8,13}\d)(?!\d)")
_ACCOUNT_RE = re.compile(
    r"\b(?:account|acct|routing|ifsc)(?:\s+(?:number|no\.?|#))?\s*(?:is|:)?\s*([A-Z0-9-]*\d[A-Z0-9-]{4,17})\b",
    re.IGNORECASE,
)


def mask_sensitive_text(text: str) -> str:
    """Mask common PII patterns for safe dashboard display and audit logs."""
    masked = _SSN_RE.sub(r"***-**-\1", text)
    masked = _PAN_RE.sub("[MASKED_PAN]", masked)
    masked = _SECRET_CODE_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[MASKED_CODE]", masked)

    def _mask_card(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        if 13 <= len(digits) <= 16:
            return f"****-****-****-{digits[-4:]}"
        return match.group(0)

    masked = _CARD_RE.sub(_mask_card, masked)

    def _mask_acct(match: re.Match[str]) -> str:
        full = match.group(0)
        val = match.group(1)
        if len(val) > 4:
            return full.replace(val, "*" * (len(val) - 4) + val[-4:])
        return full

    masked = _ACCOUNT_RE.sub(_mask_acct, masked)
    masked = _AADHAAR_RE.sub("[MASKED_NATIONAL_ID]", masked)
    masked = _EMAIL_RE.sub(r"\1***\2", masked)

    def _mask_phone(match: re.Match[str]) -> str:
        raw = match.group(1)
        digits = re.sub(r"\D", "", raw)
        if 10 <= len(digits) <= 13:
            return f"***-***-{digits[-4:]}"
        return raw

    masked = _PHONE_RE.sub(_mask_phone, masked)
    return masked


def stable_hash(value: str) -> str:
    """Create a deterministic SHA-256 hex digest for fingerprinting without storing raw secrets."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]
