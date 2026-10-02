"""Zentrale UI-Texte. Alle sichtbaren Texte laufen über ``tr(key)``.

Neue Sprache hinzufügen: Modul ``<code>.py`` mit ``TEXTS`` (gleiche Schlüssel wie ``de.py``) anlegen und unten in
``_CATALOGS`` sowie ``LANGUAGES`` eintragen. Ein Test prüft, dass jede Sprache alle Schlüssel und Platzhalter hat.
"""
from __future__ import annotations

import logging

from . import de, en

_CATALOGS: dict[str, dict[str, str]] = {"de": de.TEXTS, "en": en.TEXTS}
# Anzeigename jeweils in der eigenen Sprache
LANGUAGES: dict[str, str] = {"de": "Deutsch", "en": "English"}
DEFAULT = "de"
_lang = DEFAULT
_missing: set[str] = set()


def set_language(lang: str | None) -> None:
    global _lang
    _lang = lang if lang in _CATALOGS else DEFAULT


def current() -> str:
    return _lang


def languages() -> dict[str, str]:
    return dict(LANGUAGES)


def detect_system_language() -> str:
    """Systemsprache, falls unterstützt – sonst Englisch (bzw. Deutsch bei deutschem System)."""
    try:
        from PySide6.QtCore import QLocale
        code = QLocale.system().name().split("_")[0].lower()
    except Exception:  # noqa: BLE001
        import locale
        code = (locale.getlocale()[0] or "").split("_")[0].lower()
    return code if code in _CATALOGS else "en"


def has_text(key: str) -> bool:
    return key in _CATALOGS[_lang] or key in de.TEXTS


def tr(key: str, **kw) -> str:
    text = _CATALOGS[_lang].get(key) or de.TEXTS.get(key)
    if text is None:
        if key not in _missing:
            _missing.add(key)
            logging.getLogger(__name__).warning("Fehlender Text: %s", key)
        text = key
    if kw:
        try:
            return text.format(**kw)
        except (KeyError, IndexError, ValueError):
            return text
    return text
