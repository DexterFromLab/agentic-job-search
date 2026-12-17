"""Keep secrets out of stored free text.

Session notes, local rules, decisions, research notes and mail summaries are stored and
shown again at the start of later sessions, so a password, one-time code or API key typed
into them would keep resurfacing. :func:`refuse_secrets` blocks such text (exit code 2)
with a message that names the rule but never repeats the value.

The patterns are the repository scanner's (:data:`ajs.privacy.scan.SECRET_PATTERNS`),
plus two for prose: a password written after a label without quotes, and a one-time code.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from ..privacy.scan import SECRET_PATTERNS
from .errors import PolicyBlocked

# The scanner's password rule needs quotes (code style); in notes people write "password: Abc123!".
_PROSE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "password-in-text",
        re.compile(
            r"(?i)\b(?:password|passwd|passcode|pwd|hasło|haslo|passwort|kennwort|contraseña|mot de passe)\b"
            r"\s*(?:[:=]|is|to|jest|ist)\s*[\"'“„]?(?=[^\s\"'”]*\d)[^\s\"'”]{6,}"
        ),
    ),
    (
        "one-time-code",
        re.compile(
            r"(?i)\b(?:verification|security|confirmation|one[- ]time|login|sign[- ]in|access|auth(?:entication)?|2fa|otp)"
            r"\s+(?:code|pin|passcode)\s*(?:is|:|=|-)?\s*\d{4,8}\b"
            r"|\bkod\w*\s+(?:weryfikacyjn\w*|jednorazow\w*|dost[eę]pu|bezpiecze[nń]stwa|potwierdzaj\w*|logowania)"
            r"\s*(?:to|:|=|-)?\s*\d{4,8}\b"
            r"|\b(?:otp|pin)\s*(?:is|:|=|-)?\s*\d{4,8}\b"
        ),
    ),
]
PATTERNS: list[tuple[str, re.Pattern[str]]] = [*SECRET_PATTERNS, *_PROSE_PATTERNS]


def find_secret(text: str | None) -> str | None:
    """Name of the first secret rule that matches ``text`` (never the matched value)."""
    if not text:
        return None
    for name, pattern in PATTERNS:
        if pattern.search(text):
            return name
    return None


def refuse_secrets(what: str, fields: dict[str, Any]) -> None:
    """Raise :class:`PolicyBlocked` when any field (text or list of texts) looks like it holds a secret."""
    for field, value in fields.items():
        values: Iterable[Any] = value if isinstance(value, (list, tuple)) else [value]
        for item in values:
            rule = find_secret(item) if isinstance(item, str) else None
            if rule:
                raise PolicyBlocked(
                    f"{what}: {field} looks like it contains a password, code or key ({rule}). "
                    "Secrets are never stored in notes: describe it without the value "
                    "(for example 'verification code received, flagged to the user'). Nothing was written."
                )
