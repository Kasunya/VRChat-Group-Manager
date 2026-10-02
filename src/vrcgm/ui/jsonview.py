"""JSON-Ansicht mit Quellenwahl, Syntax-Farben, Suche, Kopieren und Speichern."""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtGui import QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QFileDialog, QPlainTextEdit, QWidget

from ..i18n import tr
from .theme import theme
from .widgets import Button, SearchField, Segmented, copy_text, hbox, json_pretty, label, vbox

TOKEN = re.compile(r'("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)')


class JsonHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.term = ""
        theme().changed.connect(self.rehighlight)

    def _fmt(self, token: str, bold=False) -> QTextCharFormat:
        f = QTextCharFormat()
        f.setForeground(theme().c(token))
        if bold:
            f.setFontWeight(600)
        return f

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        key, s, kw, num = (self._fmt("accent"), self._fmt("success"), self._fmt("info"), self._fmt("warning"))
        for m in TOKEN.finditer(text):
            if m.group(1):
                self.setFormat(m.start(1), len(m.group(1)), key if m.group(2) else s)
            elif m.group(3):
                self.setFormat(m.start(3), len(m.group(3)), kw)
            else:
                self.setFormat(m.start(4), len(m.group(4)), num)
        if self.term:
            hit = QTextCharFormat()
            hit.setBackground(theme().soft("accent", 0.45))
            low, t = text.lower(), self.term.lower()
            i = low.find(t)
            while i >= 0:
                self.setFormat(i, len(t), hit)
                i = low.find(t, i + len(t))


class JsonView(QWidget):
    def __init__(self, title: str = "daten"):
        super().__init__()
        self.title = title
        self.sources: dict = {}
        self.names: list[str] = []
        lay = vbox(spacing=8)
        self.setLayout(lay)
        self.bar = hbox(spacing=8)
        lay.addLayout(self.bar)
        self.seg: Segmented | None = None
        self.search = SearchField(tr("common.search"))
        self.search.setMaximumWidth(220)
        self.hits = label("", muted=True)
        self.copy_btn = Button(tr("common.copy"), "copy")
        self.save_btn = Button(tr("common.save"), "save")
        self.edit = QPlainTextEdit()
        self.edit.setReadOnly(True)
        self.edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.edit.setProperty("mono", True)
        f = self.edit.font()
        f.setFamilies(["Cascadia Mono", "Consolas"])
        self.edit.setFont(f)
        self.hl = JsonHighlighter(self.edit.document())
        lay.addWidget(self.edit, 1)
        self.search.textChanged.connect(self._find)
        self.copy_btn.clicked.connect(lambda: copy_text(self.edit.toPlainText()))
        self.save_btn.clicked.connect(self._save)

    def set_sources(self, sources: dict) -> None:
        self.sources = sources
        self.names = list(sources)
        while self.bar.count():
            item = self.bar.takeAt(0)
            if item.widget() and item.widget() not in (self.search, self.hits, self.copy_btn, self.save_btn):
                item.widget().deleteLater()
        self.seg = Segmented(self.names)
        self.seg.changed.connect(lambda i: self.show_source(self.names[i]))
        for w in (self.seg,):
            self.bar.addWidget(w)
        self.bar.addStretch(1)
        for w in (self.hits, self.search, self.copy_btn, self.save_btn):
            self.bar.addWidget(w)
        if self.names:
            self.show_source(self.names[0])

    def show_source(self, name: str) -> None:
        data = self.sources.get(name)
        self.edit.setPlainText(tr("json.none") if data is None else json_pretty(data))
        self._find()

    def _find(self) -> None:
        term = self.search.text().strip()
        self.hl.term = term
        self.hl.rehighlight()
        if term:
            n = self.edit.toPlainText().lower().count(term.lower())
            self.hits.setText(tr("json.hits", n=n))
            self.edit.find(term)
        else:
            self.hits.setText("")

    def _save(self) -> None:
        name = self.names[self.seg.index] if self.seg and self.names else "daten"
        safe = re.sub(r"[^\w.-]+", "_", f"{self.title}-{name}")
        path, _ = QFileDialog.getSaveFileName(self, tr("common.save"), safe + ".json", "JSON (*.json)")
        if path:
            Path(path).write_text(self.edit.toPlainText(), encoding="utf-8")
