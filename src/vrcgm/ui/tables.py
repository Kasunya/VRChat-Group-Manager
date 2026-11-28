"""Tabellen auf Basis von QAbstractTableModel (performant auch bei vielen tausend Zeilen)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, QSortFilterProxyModel, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QStyledItemDelegate, QTableView

from . import anim
from .images import images
from .theme import theme
from .widgets import mix, rounded_pixmap

ROW_H = 44
AVATAR = 28


@dataclass
class Col:
    header: str
    value: Callable[[dict], Any]
    width: int | None = None
    avatar: Callable[[dict], str] | None = None
    sort: Callable[[dict], Any] | None = None
    color: Callable[[dict], str] | None = None  # Theme-Token für die Textfarbe
    tooltip: Callable[[dict], str] | None = None
    stretch: bool = False


class RecordModel(QAbstractTableModel):
    def __init__(self, cols: list[Col], parent=None):
        super().__init__(parent)
        self.cols = cols
        self.rows: list[dict] = []
        self._pix: dict[str, QPixmap] = {}
        self._url_rows: dict[str, set[int]] = {}
        images().loaded.connect(self._img_loaded)
        theme().changed.connect(self._theme_changed)

    # ---------------------------------------------------------------- Daten
    def set_rows(self, rows: list[dict]) -> None:
        self.beginResetModel()
        self.rows = list(rows)
        self._url_rows.clear()
        self.endResetModel()

    def append_rows(self, rows: list[dict]) -> None:
        if not rows:
            return
        start = len(self.rows)
        self.beginInsertRows(QModelIndex(), start, start + len(rows) - 1)
        self.rows.extend(rows)
        self.endInsertRows()

    def refresh(self) -> None:
        """Inhalte der Zeilen haben sich geändert (nicht ihre Anzahl/Reihenfolge).

        Nie ``layoutChanged`` ohne ``layoutAboutToBeChanged`` senden: Der Sortier-/Filter-Proxy greift dann auf
        ungültige Zeilen zu -> Zugriffsverletzung (Absturz) beim Malen oder bei Mausbewegungen."""
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(self.cols) - 1))

    def row(self, i: int) -> dict:
        return self.rows[i]

    def update_where(self, pred: Callable[[dict], bool], fn: Callable[[dict], None]) -> None:
        for i, r in enumerate(self.rows):
            if pred(r):
                fn(r)
                self.dataChanged.emit(self.index(i, 0), self.index(i, len(self.cols) - 1))

    def remove_where(self, pred: Callable[[dict], bool]) -> None:
        for i in range(len(self.rows) - 1, -1, -1):
            if pred(self.rows[i]):
                self.beginRemoveRows(QModelIndex(), i, i)
                self.rows.pop(i)
                self.endRemoveRows()
        self._url_rows.clear()

    # ---------------------------------------------------------------- Qt-API
    def rowCount(self, parent=QModelIndex()):  # noqa: N802
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):  # noqa: N802
        return 0 if parent.isValid() else len(self.cols)

    def headerData(self, section, orientation, role=Qt.DisplayRole):  # noqa: N802
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.cols[section].header
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row, col = self.rows[index.row()], self.cols[index.column()]
        if role == Qt.DisplayRole:
            v = col.value(row)
            return "" if v is None else str(v)
        if role == Qt.UserRole:
            return row
        if role == Qt.UserRole + 1:
            return col.sort(row) if col.sort else col.value(row)
        if role == Qt.DecorationRole and col.avatar:
            return self._avatar(col.avatar(row), index.row())
        if role == Qt.ForegroundRole and col.color:
            token = col.color(row)
            return theme().c(token) if token else None
        if role == Qt.ToolTipRole:
            if col.tooltip:
                return col.tooltip(row)
            v = col.value(row)
            return str(v) if v and len(str(v)) > 40 else None
        return None

    def _avatar(self, url: str, row: int):
        if not url:
            return self._placeholder()
        pm = self._pix.get(url)
        if pm is not None:
            return pm
        self._url_rows.setdefault(url, set()).add(row)
        img = images().get(url)
        if img is not None:
            return self._make(url, img)
        return self._placeholder()

    def _make(self, url: str, img: QImage) -> QPixmap:
        pm = rounded_pixmap(img, AVATAR, AVATAR, 0, circle=True, dpr=2.0)
        self._pix[url] = pm
        if len(self._pix) > 3000:
            self._pix.clear()
        return pm

    def _placeholder(self) -> QPixmap:
        pm = self._pix.get("__ph__")
        if pm is None:
            pm = QPixmap(AVATAR * 2, AVATAR * 2)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(theme().c("hover"))
            p.drawEllipse(0, 0, AVATAR * 2, AVATAR * 2)
            p.end()
            pm.setDevicePixelRatio(2.0)
            self._pix["__ph__"] = pm
        return pm

    def _img_loaded(self, url: str, img: QImage) -> None:
        rows = self._url_rows.pop(url, None)
        if not rows:
            return
        self._make(url, img)
        for r in rows:
            if r < len(self.rows):
                idx = self.index(r, 0)
                self.dataChanged.emit(idx, idx, [Qt.DecorationRole])

    def _theme_changed(self):
        self._pix.pop("__ph__", None)


class FilterProxy(QSortFilterProxyModel):
    def __init__(self, search_text: Callable[[dict], str], parent=None):
        super().__init__(parent)
        self.search_text = search_text
        self.query = ""
        self.predicate: Callable[[dict], bool] | None = None
        self.setSortRole(Qt.UserRole + 1)

    def _changing(self) -> None:
        if hasattr(self, "beginFilterChange"):  # Qt >= 6.9
            self.beginFilterChange()

    def _changed(self) -> None:
        if hasattr(self, "endFilterChange"):
            self.endFilterChange()
        else:
            self.invalidateFilter()

    def set_query(self, q: str) -> None:
        self._changing()
        self.query = q.lower().strip()
        self._changed()

    def set_predicate(self, pred: Callable[[dict], bool] | None) -> None:
        self._changing()
        self.predicate = pred
        self._changed()

    def filterAcceptsRow(self, source_row, source_parent):  # noqa: N802
        row = self.sourceModel().rows[source_row]
        if self.predicate and not self.predicate(row):
            return False
        return not self.query or self.query in self.search_text(row).lower()

    def lessThan(self, a, b):  # noqa: N802
        va, vb = a.data(Qt.UserRole + 1), b.data(Qt.UserRole + 1)
        try:
            return (va is None, va) < (vb is None, vb)
        except TypeError:
            return str(va) < str(vb)


class _Delegate(QStyledItemDelegate):
    def __init__(self, view: "Table"):
        super().__init__(view)
        self.view = view

    def paint(self, p: QPainter, opt, index):
        t = theme()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect
        selected = bool(opt.state & QStyle.State_Selected)
        h = self.view.hover_value(index.row())
        if selected:
            p.fillRect(r, t.soft("accent", 0.22))
        elif h > 0:
            bg = t.c("hover")
            bg.setAlphaF(0.8 * h)
            p.fillRect(r, bg)
        p.setPen(mix(t.c("border"), t.c("panel"), 0.5))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        x = r.x() + 12
        deco = index.data(Qt.DecorationRole)
        if isinstance(deco, QPixmap):
            p.drawPixmap(x, r.y() + (r.height() - AVATAR) // 2, deco)
            x += AVATAR + 10
        fg = index.data(Qt.ForegroundRole)
        p.setPen(fg if fg is not None else t.c("text"))
        text = index.data(Qt.DisplayRole) or ""
        tr_ = QRect(x, r.y(), r.right() - x - 8, r.height())
        p.drawText(tr_, Qt.AlignVCenter | Qt.AlignLeft, p.fontMetrics().elidedText(text, Qt.ElideRight, tr_.width()))
        p.restore()

    def sizeHint(self, opt, index):  # noqa: N802
        s = super().sizeHint(opt, index)
        s.setHeight(ROW_H)
        return s


class Table(QTableView):
    """Tabelle mit animiertem Hover, Avataren und Zeilenauswahl."""

    def __init__(self, model: RecordModel, search_text: Callable[[dict], str] | None = None, parent=None,
                 multi: bool = False):
        super().__init__(parent)
        self.source = model
        self.proxy = FilterProxy(search_text or (lambda r: " ".join(str(c.value(r)) for c in model.cols)), self)
        self.proxy.setSourceModel(model)
        self.setModel(self.proxy)
        self.setItemDelegate(_Delegate(self))
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection if multi else QAbstractItemView.SingleSelection)
        self.setShowGrid(False)
        self.setSortingEnabled(True)
        self.setMouseTracking(True)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(ROW_H)
        self.setWordWrap(False)
        hh = self.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i, c in enumerate(model.cols):
            if c.stretch:
                hh.setSectionResizeMode(i, QHeaderView.Stretch)
            elif c.width:
                self.setColumnWidth(i, c.width)
        if not any(c.stretch for c in model.cols):
            hh.setStretchLastSection(True)
        # Zwei wiederverwendbare Übergänge: Zeile unter der Maus (ein) und zuletzt verlassene Zeile (aus)
        self._hover_row = -1
        self._out_row = -1
        repaint = lambda _v: self.viewport().update()  # noqa: E731
        self._in = anim.Fader(self, repaint, 160)
        self._out = anim.Fader(self, repaint, 160)
        self.sortByColumn(-1, Qt.AscendingOrder)

    # ---------------------------------------------------------------- Hover
    def hover_value(self, row: int) -> float:
        if row < 0:
            return 0.0
        if row == self._hover_row:
            return self._in.value
        if row == self._out_row:
            return self._out.value
        return 0.0

    def _hover_to(self, row: int) -> None:
        if row == self._hover_row:
            return
        if self._hover_row >= 0:  # bisherige Zeile ausblenden
            self._out_row = self._hover_row
            self._out.value = self._in.value
            self._out.to(0.0)
        self._hover_row = row
        self._in.value = 0.0
        if row >= 0:
            self._in.to(1.0)
        self.viewport().update()

    def mouseMoveEvent(self, e):  # noqa: N802
        self._hover_to(self.rowAt(int(e.position().y())))
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._hover_to(-1)
        super().leaveEvent(e)

    # ---------------------------------------------------------------- Auswahl
    def selected_rows(self) -> list[dict]:
        rows = sorted({self.proxy.mapToSource(i).row() for i in self.selectionModel().selectedRows()})
        return [self.source.rows[r] for r in rows if r < len(self.source.rows)]

    def current_row(self) -> dict | None:
        sel = self.selected_rows()
        return sel[0] if sel else None

    def row_at(self, pos) -> dict | None:
        idx = self.indexAt(pos)
        if not idx.isValid():
            return None
        return self.source.rows[self.proxy.mapToSource(idx).row()]
