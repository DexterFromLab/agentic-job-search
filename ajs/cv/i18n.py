"""Localized labels for CV output (section headings, "present", language levels).

Add a language by adding one dictionary. Missing keys fall back to English.
"""

from __future__ import annotations

SECTIONS = ("summary", "skills", "experience", "projects", "education", "certifications", "languages", "links")

LABELS: dict[str, dict[str, str]] = {
    "en": {
        "summary": "Summary",
        "skills": "Skills",
        "experience": "Experience",
        "projects": "Projects",
        "education": "Education",
        "certifications": "Certifications",
        "languages": "Languages",
        "links": "Links",
        "present": "present",
        "native": "native",
        "issued": "issued",
        "expires": "expires",
        "cv": "CV",
        "other": "Other",
    },
    "pl": {
        "summary": "Podsumowanie",
        "skills": "Umiejętności",
        "experience": "Doświadczenie zawodowe",
        "projects": "Projekty",
        "education": "Wykształcenie",
        "certifications": "Certyfikaty",
        "languages": "Języki",
        "links": "Linki",
        "present": "obecnie",
        "native": "ojczysty",
        "issued": "wydany",
        "expires": "ważny do",
        "cv": "CV",
        "other": "Inne",
    },
    "de": {
        "summary": "Profil",
        "skills": "Kenntnisse",
        "experience": "Berufserfahrung",
        "projects": "Projekte",
        "education": "Ausbildung",
        "certifications": "Zertifikate",
        "languages": "Sprachen",
        "links": "Links",
        "present": "heute",
        "native": "Muttersprache",
        "issued": "ausgestellt",
        "expires": "gültig bis",
        "cv": "Lebenslauf",
        "other": "Sonstiges",
    },
}

SUPPORTED_LANGUAGES = tuple(LABELS)


def label(language: str | None, key: str) -> str:
    lang = (language or "en").lower().split("-")[0]
    return LABELS.get(lang, LABELS["en"]).get(key) or LABELS["en"].get(key, key)


def headings(language: str | None, overrides: dict[str, str] | None = None) -> dict[str, str]:
    out = {s: label(language, s) for s in SECTIONS}
    for key, value in (overrides or {}).items():
        if key in out and isinstance(value, str) and value.strip():
            out[key] = value.strip()
    return out


def language_level_label(level: str, language: str | None) -> str:
    """CEFR codes stay as they are; ``native`` is localized."""
    return label(language, "native") if level == "native" else level
