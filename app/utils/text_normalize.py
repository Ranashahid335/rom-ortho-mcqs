"""Text normalization helpers for duplicate MCQ detection."""

from __future__ import annotations

import re
import unicodedata

_QUESTION_PREFIX_RE = re.compile(
    r"^\s*(?:(?:question|mcq|q)\s*)?\d+\s*[\.\):\-]\s*",
    re.IGNORECASE,
)
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_mcq_stem(text: str) -> str:
    """Normalize a question stem so numbering and punctuation differences match."""
    stem = _QUESTION_PREFIX_RE.sub("", text, count=1).lower()
    stem = "".join(
        " " if unicodedata.category(character).startswith("P") else character
        for character in stem
    )
    return _WHITESPACE_RE.sub(" ", stem).strip()
