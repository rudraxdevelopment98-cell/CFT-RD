"""Time-based one-time codes (RFC 6238), the 6-digit codes an authenticator
app (Google Authenticator, Microsoft Authenticator, Authy...) shows.

Used as the second factor for admin actions in the portal. Standard library
only, so there is no extra dependency to install.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time
from urllib.parse import quote

STEP = 30
DIGITS = 6


def new_secret() -> str:
    """A random 160-bit secret, base32 (what authenticator apps accept)."""
    return base64.b32encode(os.urandom(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    s = secret.replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret: str, counter: int, digits: int = DIGITS) -> str:
    h = hmac.new(_key(secret), counter.to_bytes(8, "big"), hashlib.sha1).digest()
    off = h[-1] & 0x0F
    n = (int.from_bytes(h[off:off + 4], "big") & 0x7FFFFFFF) % 10 ** digits
    return f"{n:0{digits}d}"


def now_code(secret: str, t: float | None = None) -> str:
    return code_at(secret, int((time.time() if t is None else t) // STEP))


def verify(secret: str, code: str, t: float | None = None, window: int = 1):
    """Return the matching time-step counter, or None. Accepts the previous
    and next 30-second step too, for clock drift."""
    code = (code or "").strip().replace(" ", "")
    if not (code.isdigit() and len(code) == DIGITS):
        return None
    counter = int((time.time() if t is None else t) // STEP)
    for c in range(counter - window, counter + window + 1):
        if hmac.compare_digest(code_at(secret, c), code):
            return c
    return None


def provisioning_uri(secret: str, account: str, issuer: str = "Trading Bot") -> str:
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}"
            f"?secret={secret}&issuer={quote(issuer)}&digits={DIGITS}&period={STEP}")
