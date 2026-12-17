"""One text normalization for matching names and titles (deduplication, company keys, cooldown).

:func:`fold` lower-cases, removes accents and keeps letters and digits of every script,
so "Główny Inżynier", "GLOWNY inzynier" and "glowny-inzynier" match, and a Cyrillic or
Greek title keeps its words instead of collapsing to an empty string.
"""

from __future__ import annotations

import re
import unicodedata

# Letters that do not decompose into a base letter plus an accent under NFKD.
_SPECIAL = str.maketrans(
    {
        "ł": "l",
        "ø": "o",
        "đ": "d",
        "ð": "d",
        "ħ": "h",
        "ı": "i",
        "ŀ": "l",
        "ŧ": "t",
        "þ": "th",
        "æ": "ae",
        "œ": "oe",
        "ß": "ss",
    }
)
_KEEP = re.compile(r"[^\w+#]+")


def fold(value: str | None) -> str:
    """Lower-case words of any script, without accents, separated by single spaces.

    ``+`` and ``#`` are kept (C++, C#); everything else that is not a letter or digit
    becomes a space.
    """
    text = (value or "").casefold().translate(_SPECIAL)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    text = _KEEP.sub(" ", text).replace("_", " ")
    return re.sub(r"\s+", " ", text).strip()
