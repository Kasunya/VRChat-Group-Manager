"""Kartenansicht für Mitglieder (wie VRCX): Banner, rundes Profilbild, Name. Nutzt dasselbe Filter-Modell und
dieselbe Auswahl wie die Tabelle – Suche, Rollenfilter und Aktionen gelten für beide Ansichten."""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate

from ..core import fields as F
from .images import images
from .tables import Table
from .theme import theme
from .widgets import mix

CARD_W, CARD_H = 250, 186
BANNER_H = 100
AVATAR = 58


def member_banner(m: dict) -> tuple[str, str]:
    """(Banner-URL, Bannerfarbe) eines Gruppenmitglieds."""
    u = F.member_user(m)
    return F.get(u, "bannerUrl") or F.user_banner(u), F.get(u, "bannerColor") or ""


def _cover(p: QPainter, img, rect: QRect) -> None:
    """Bild füllend (zugeschnitten) zeichnen."""
    if img.isNull():
        return
    scale = max(rect.width() / img.width(), rect.height() / img.height())
    sw, sh = rect.width() / scale, rect.height() / scale
    src = QRectF((img.width() - sw) / 2, (img.height() - sh) / 2, sw, sh)
    p.drawImage(QRectF(rect), img, src)


class _CardDelegate(QStyledItemDelegate):
    def paint(self, p: QPainter, opt, index):
        m = index.data(Qt.UserRole)
        if not isinstance(m, dict):
            return
        t = theme()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = opt.rect.adjusted(8, 8, -8, -8)
        rad = t.radius + 2
        selected = bool(opt.state & QStyle.State_Selected)
        hover = bool(opt.state & QStyle.State_MouseOver)
        card = QPainterPath()
        card.addRoundedRect(QRectF(r), rad, rad)
        p.fillPath(card, t.c("panel_alt") if hover else t.c("panel"))

        # Banner (Bild oder Farbe), oben abgerundet
        p.save()
        p.setClipPath(card)
        banner = QRect(r.x(), r.y(), r.width(), BANNER_H)
        url, color = member_banner(m)
        img = images().get(url) if url else None
        if img is not None:
            _cover(p, img, banner)
        else:
            p.fillRect(banner, QColor(color) if color and QColor(color).isValid() else mix(t.c("panel_alt"), t.c("accent"), 0.15))
        p.restore()

        # Profilbild, überlappt den Banner
        av = QRect(r.x() + 14, r.y() + BANNER_H - AVATAR // 2, AVATAR, AVATAR)
        circle = QPainterPath()
        circle.addEllipse(QRectF(av))
        p.fillPath(circle, t.c("panel_alt"))
        icon = images().get(F.member_icon(m))
        if icon is not None:
            p.save()
            p.setClipPath(circle)
            _cover(p, icon, av)
            p.restore()
        p.setPen(QPen(t.c("panel"), 3))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(av).adjusted(-1, -1, 1, 1))

        # Name
        f = QFont(p.font())
        f.setPixelSize(t.font_size + 4)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(t.c("text"))
        name_rect = QRect(r.x() + 14, av.bottom() + 6, r.width() - 28, r.bottom() - av.bottom() - 10)
        p.drawText(name_rect, Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(F.member_name(m), Qt.ElideRight, name_rect.width()))

        # Rahmen: Auswahl/Hover
        border = t.c("accent") if selected else mix(t.c("border"), t.c("accent"), 0.6 if hover else 0.0)
        p.setPen(QPen(border, 2 if selected else 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(r).adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
        p.restore()

    def sizeHint(self, opt, index):  # noqa: N802
        return QSize(CARD_W, CARD_H)


class CardGrid(QListView):
    """Raster aus Mitgliederkarten über dem Filtermodell einer :class:`Table`."""

    def __init__(self, table: Table, parent=None):
        super().__init__(parent)
        self.table = table
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setUniformItemSizes(True)
        self.setGridSize(QSize(CARD_W, CARD_H))
        self.setSpacing(0)
        self.setMouseTracking(True)
        self.setFrameShape(QListView.NoFrame)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(table.selectionMode())
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(24)
        self.setStyleSheet("QListView { background: transparent; border: none; }")
        self.setModel(table.proxy)
        self.setSelectionModel(table.selectionModel())  # gemeinsame Auswahl mit der Tabelle
        self.setItemDelegate(_CardDelegate(self))
        images().loaded.connect(lambda *_: self.viewport().update() if self.isVisible() else None)
        theme().changed.connect(self.viewport().update)

    def row_at(self, pos) -> dict | None:
        idx = self.indexAt(pos)
        return idx.data(Qt.UserRole) if idx.isValid() else None
