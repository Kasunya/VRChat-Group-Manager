"""App-Logdatei mit Rotation. Cookies, Tokens und Passwörter werden vor dem Schreiben entfernt."""
from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

_PATTERNS = [
    (re.compile(r"(auth(?:cookie)?_[0-9a-fA-F-]{8,})"), "auth_***"),
    (re.compile(r"((?:auth|twoFactorAuth)=)[^;\s\"']+", re.I), r"\1***"),
    (re.compile(r"(Authorization:\s*Basic\s+)\S+", re.I), r"\1***"),
    (re.compile(r"(\"?(?:password|passwort|code)\"?\s*[:=]\s*)\"?[^\s,\"}]+", re.I), r"\1***"),
]


def redact(text: str) -> str:
    for rx, repl in _PATTERNS:
        text = rx.sub(repl, text)
    return text


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def setup_logging(folder: Path, level: int = logging.INFO) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "vrcgm.log"
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    root.addHandler(handler)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    return path
