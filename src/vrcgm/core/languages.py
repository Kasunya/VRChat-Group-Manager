"""Sprachen für Gruppen und Events: 3-Buchstaben-Codes (ISO 639-3) wie auf vrchat.com, mit Eigennamen."""
from __future__ import annotations

LANGUAGES: dict[str, str] = {
    "eng": "English", "deu": "Deutsch", "fra": "Français", "spa": "Español", "ita": "Italiano",
    "por": "Português", "nld": "Nederlands", "pol": "Polski", "rus": "Русский", "ukr": "Українська",
    "ces": "Čeština", "hun": "Magyar", "ron": "Română", "swe": "Svenska", "nor": "Norsk", "dan": "Dansk",
    "fin": "Suomi", "tur": "Türkçe", "ell": "Ελληνικά", "heb": "עברית", "ara": "العربية", "jpn": "日本語",
    "kor": "한국어", "zho": "中文", "tha": "ภาษาไทย", "vie": "Tiếng Việt", "ind": "Bahasa Indonesia",
    "msa": "Bahasa Melayu", "fil": "Filipino",
    "ase": "American Sign Language", "bfi": "British Sign Language", "dse": "Nederlandse Gebarentaal",
    "fsl": "Langue des Signes Française", "jsl": "日本手話", "kvk": "한국 수어",
}


def language_name(code: str) -> str:
    return LANGUAGES.get((code or "").lower(), (code or "").upper())
