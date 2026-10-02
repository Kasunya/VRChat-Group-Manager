"""Zentrale UI-Texte. Alle sichtbaren Texte laufen über ``tr(key)``; neue Sprachen = neues Modul
mit demselben Wörterbuch (z. B. ``en.py``)."""
from __future__ import annotations

import logging

from . import de

_CATALOGS = {"de": de.TEXTS}
_lang = "de"
_missing: set[str] = set()


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in _CATALOGS else "de"


def languages() -> list[str]:
    return list(_CATALOGS)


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
