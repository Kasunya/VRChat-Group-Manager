"""Lucide-Icons (lokal mitgeliefert, ISC-Lizenz) in beliebiger Theme-Farbe."""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from .theme import theme


def assets_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    p = base / "vrcgm" / "assets" if (base / "vrcgm" / "assets").exists() else base / "assets"
    return p


@lru_cache(maxsize=None)
def _svg(name: str) -> str:
    path = assets_dir() / "icons" / f"{name}.svg"
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                'stroke-width="2"><circle cx="12" cy="12" r="9"/></svg>')


@lru_cache(maxsize=2048)
def _pixmap(name: str, color: str, size: int, dpr: float, stroke: float) -> QPixmap:
    svg = _svg(name).replace("currentColor", color)
    if stroke != 2:
        svg = svg.replace('stroke-width="2"', f'stroke-width="{stroke}"')
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    renderer.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def pixmap(name: str, color: str | None = None, size: int = 18, stroke: float = 2) -> QPixmap:
    app = QApplication.instance()
    dpr = app.devicePixelRatio() if app else 1.0
    return _pixmap(name, color or theme().hex("text"), size, max(1.0, dpr), stroke)


def icon(name: str, color: str | None = None, size: int = 18) -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size))
    ic.addPixmap(pixmap(name, theme().hex("text_muted"), size), QIcon.Disabled)
    return ic


def app_icon() -> QIcon:
    path = assets_dir() / "app.ico"
    return QIcon(str(path)) if path.exists() else QIcon()
