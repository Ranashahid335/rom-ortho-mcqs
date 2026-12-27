"""Allow-list of orthopaedic references the AI may cite."""

from __future__ import annotations

import re

# (canonical title, lowercase phrase that identifies it)
TRUSTED_REFERENCES: tuple[tuple[str, str], ...] = (
    ("Campbell's Operative Orthopaedics", "campbell"),
    ("Rockwood and Green's Fractures in Adults", "rockwood and green"),
    ("Rockwood and Wilkins' Fractures in Children", "rockwood and wilkins"),
    ("Miller's Review of Orthopaedics", "miller"),
    ("Apley & Solomon's System of Orthopaedics and Trauma", "apley"),
    ("Green's Operative Hand Surgery", "green's operative hand"),
    ("Tachdjian's Pediatric Orthopaedics", "tachdjian"),
    ("Skeletal Trauma (Browner)", "skeletal trauma"),
    ("Turek's Orthopaedics", "turek"),
    ("Insall & Scott Surgery of the Knee", "insall"),
    ("AAOS Comprehensive Orthopaedic Review", "aaos"),
    ("AO Surgery Reference", "ao surgery reference"),
    ("Netter's Concise Orthopaedic Anatomy", "netter"),
    ("Hoppenfeld's Surgical Exposures in Orthopaedics", "hoppenfeld"),
)

TRUSTED_TITLES = "; ".join(title for title, _ in TRUSTED_REFERENCES)

_PAGE_NUMBERS = re.compile(r"[,;]?\s*\b(?:pp?\.|pages?)\s*\d+(?:\s*[-–]\s*\d+)?", re.IGNORECASE)


def trusted_only(values: object) -> list[str]:
    """Keep citations naming an allow-listed book. Page numbers are dropped as unverifiable."""
    if not isinstance(values, list):
        return []
    kept: list[str] = []
    for value in values:
        text = _PAGE_NUMBERS.sub("", str(value)).strip()[:255]
        if text and any(key in text.lower() for _, key in TRUSTED_REFERENCES) and text not in kept:
            kept.append(text)
    return kept[:5]
