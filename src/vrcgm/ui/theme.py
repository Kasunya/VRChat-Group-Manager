"""Theme-System: alle Farben ausschließlich über Tokens. Änderungen wirken live (Signal ``changed``)."""
from __future__ import annotations

import json
from string import Template

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QApplication

from ..i18n import tr

COLOR_TOKENS = ("bg", "sidebar", "panel", "panel_alt", "hover", "border", "text", "text_muted",
                "accent", "accent_text", "danger", "warning", "success", "info", "input_bg")

# Anzeigenamen für die Einstellungsseite (über i18n-Schlüssel)
EDITABLE_TOKENS = ("accent", "bg", "sidebar", "panel", "panel_alt", "border", "text", "text_muted",
                   "danger", "warning", "success", "info")

PRESETS: dict[str, dict] = {
    "Dunkel (VRCX)": {
        "bg": "#101014", "sidebar": "#15151b", "panel": "#1a1a21", "panel_alt": "#20202a", "hover": "#262631",
        "border": "#2b2b36", "text": "#e9e9f0", "text_muted": "#8d8d9c", "accent": "#7c4dff",
        "accent_text": "#ffffff", "danger": "#e5484d", "warning": "#f5a524", "success": "#30a46c",
        "info": "#3e9bf5", "input_bg": "#14141a",
        # Vertrauensstufen wie in VRCX (andere Themes erben diese Farben)
        "trust_trusted": "#8143e6", "trust_known": "#ff7b42", "trust_user": "#2bcf5c", "trust_new": "#1778ff",
        "trust_visitor": "#cccccc"},
    "Hell": {
        "bg": "#f4f5f8", "sidebar": "#ffffff", "panel": "#ffffff", "panel_alt": "#f0f1f5", "hover": "#e9eaf0",
        "border": "#dfe1e8", "text": "#1b1c22", "text_muted": "#6b6e7b", "accent": "#6d3cf0",
        "accent_text": "#ffffff", "danger": "#d93036", "warning": "#c27803", "success": "#1f8a54",
        "info": "#1f74d1", "input_bg": "#ffffff",
        "trust_user": "#1f9d48", "trust_visitor": "#8a8a8a"},
    "AMOLED-Schwarz": {
        "bg": "#000000", "sidebar": "#000000", "panel": "#0b0b0d", "panel_alt": "#111114", "hover": "#18181c",
        "border": "#1e1e23", "text": "#f2f2f5", "text_muted": "#85858f", "accent": "#8b5cf6",
        "accent_text": "#ffffff", "danger": "#ef4444", "warning": "#f59e0b", "success": "#22c55e",
        "info": "#3b82f6", "input_bg": "#060608"},
    "Nord": {
        "bg": "#2e3440", "sidebar": "#2b303b", "panel": "#3b4252", "panel_alt": "#434c5e", "hover": "#4c566a",
        "border": "#4c566a", "text": "#eceff4", "text_muted": "#a3abbd", "accent": "#88c0d0",
        "accent_text": "#2e3440", "danger": "#bf616a", "warning": "#ebcb8b", "success": "#a3be8c",
        "info": "#81a1c1", "input_bg": "#2b303b"},
    "Mitternachtsblau": {
        "bg": "#0b1120", "sidebar": "#0e1528", "panel": "#121a30", "panel_alt": "#18223c", "hover": "#1e2a48",
        "border": "#23304f", "text": "#e6ebf5", "text_muted": "#8a96b3", "accent": "#3b82f6",
        "accent_text": "#ffffff", "danger": "#f05252", "warning": "#f5a524", "success": "#2fb37a",
        "info": "#38bdf8", "input_bg": "#0d1426"},
}

DEFAULT_PRESET = "Dunkel (VRCX)"
# Preset-Namen sind gespeicherte Kennungen; angezeigt wird die Übersetzung (``theme.preset.<key>``)
PRESET_KEYS = {"Dunkel (VRCX)": "dark", "Hell": "light", "AMOLED-Schwarz": "amoled", "Nord": "nord",
               "Mitternachtsblau": "midnight"}


def preset_display_name(name: str) -> str:
    key = PRESET_KEYS.get(name)
    return tr(f"theme.preset.{key}") if key else name
DEFAULT_LAYOUT = {"font_size": 13, "radius": 10, "font_family": "Segoe UI"}


def _rgba(color: str, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha:.2f})"


def _mix(a: str, b: str, t: float) -> str:
    ca, cb = QColor(a), QColor(b)
    return QColor(int(ca.red() + (cb.red() - ca.red()) * t), int(ca.green() + (cb.green() - ca.green()) * t),
                  int(ca.blue() + (cb.blue() - ca.blue()) * t)).name()


QSS = Template("""
* { font-family: "$font_family"; font-size: ${fs}px; color: $text; }
QMainWindow, QDialog, #Root { background: $bg; }
QDialog[embedded="true"] { background: transparent; }
QWidget#PageHost, QWidget#Page, QStackedWidget#Content, QScrollArea#PageScroll > QWidget > QWidget { background: $bg; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QToolTip { background: $panel_alt; color: $text; border: 1px solid $border; padding: 6px 8px; border-radius: 6px; }
QLabel { background: transparent; }
QLabel[muted="true"] { color: $text_muted; }
QLabel[h1="true"] { font-size: ${fs_h1}px; font-weight: 600; }
QLabel[h2="true"] { font-size: ${fs_h2}px; font-weight: 600; }
QLabel[section="true"] { color: $text_muted; font-size: ${fs_small}px; font-weight: 700; letter-spacing: 1px; }
QLabel[link="true"] { color: $accent; }
QLabel[error="true"] { color: $danger; }
QLabel[mono="true"] { font-family: "Cascadia Mono", "Consolas"; }

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit {
    background: $input_bg; border: 1px solid $border; border-radius: ${r_small}px; padding: 6px 10px;
    selection-background-color: $accent; selection-color: $accent_text; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus, QDateEdit:focus {
    border: 1px solid $accent; }
QLineEdit:disabled, QComboBox:disabled { color: $text_muted; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: $panel_alt; border: 1px solid $border; selection-background-color: $hover;
    selection-color: $text; outline: none; padding: 4px; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 16px; border: none; }

QCheckBox, QRadioButton { spacing: 8px; background: transparent; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; border: 1px solid $border;
    background: $input_bg; border-radius: 4px; }
QRadioButton::indicator { border-radius: 8px; }
QCheckBox::indicator:checked, QRadioButton::indicator:checked { background: $accent; border-color: $accent; }
QCheckBox::indicator:checked { image: url("$check_icon"); }
QCheckBox::indicator:disabled { background: $panel_alt; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle { background: $hover; border-radius: 4px; min-height: 24px; min-width: 24px; }
QScrollBar::handle:hover { background: $border_strong; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QTableView, QListView, QTreeView { background: $panel; border: 1px solid $border; border-radius: ${r}px;
    alternate-background-color: $panel; gridline-color: transparent; outline: none;
    selection-background-color: $accent_soft; selection-color: $text; }
QTableView::item, QListView::item { border: none; padding: 0 6px; }
QHeaderView { background: transparent; border: none; }
QHeaderView::section { background: $panel; color: $text_muted; border: none; border-bottom: 1px solid $border;
    padding: 8px 10px; font-weight: 600; font-size: ${fs_small}px; }
QTableCornerButton::section { background: $panel; border: none; }

QTabBar { background: transparent; }
QTabBar::tab { background: transparent; color: $text_muted; padding: 8px 14px; margin-right: 4px;
    border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: $text; border-bottom: 2px solid $accent; }
QTabBar::tab:hover { color: $text; }
QTabWidget::pane { border: none; }

QMenu { background: $panel_alt; border: 1px solid $border; border-radius: ${r_small}px; padding: 6px; }
QMenu::item { padding: 6px 18px 6px 10px; border-radius: 6px; }
QMenu::item:selected { background: $hover; }
QMenu::item:disabled { color: $text_muted; }
QMenu::separator { height: 1px; background: $border; margin: 4px 6px; }

QProgressBar { background: $panel_alt; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }
QProgressBar::chunk { background: $accent; border-radius: 4px; }

QSplitter::handle { background: $bg; }
QCalendarWidget QWidget { background: $panel_alt; }
""")


class ThemeManager(QObject):
    changed = Signal()

    def __init__(self, settings=None, db=None):
        super().__init__()
        self.settings, self.db = settings, db
        self.preset_name = DEFAULT_PRESET
        self.tokens: dict = {}
        self.load_from_settings()

    # ---------------------------------------------------------------- Daten
    def custom_themes(self) -> dict[str, dict]:
        return self.db.themes() if self.db else {}

    def all_presets(self) -> dict[str, dict]:
        return {**PRESETS, **self.custom_themes()}

    def load_from_settings(self) -> None:
        name = self.settings.get("theme") if self.settings else DEFAULT_PRESET
        overrides = (self.settings.get("theme_overrides") if self.settings else {}) or {}
        self._compose(name, overrides)

    def _compose(self, name: str, overrides: dict) -> None:
        presets = self.all_presets()
        if name not in presets:
            name = DEFAULT_PRESET
        base = {**PRESETS[DEFAULT_PRESET], **DEFAULT_LAYOUT, **presets[name]}
        self.preset_name = name
        # Eckenradius ist nicht mehr einstellbar: immer der Standardwert
        self.tokens = {**base, **{k: v for k, v in overrides.items() if k in base and k != "radius"}}

    def set_preset(self, name: str) -> None:
        if self.settings:
            self.settings.set("theme", name)
            self.settings.set("theme_overrides", {})
        self._compose(name, {})
        self.apply()

    def set_token(self, key: str, value) -> None:
        overrides = dict(self.settings.get("theme_overrides") or {}) if self.settings else {}
        overrides[key] = value
        if self.settings:
            self.settings.set("theme_overrides", overrides)
        self._compose(self.preset_name, overrides)
        self.apply()

    def reset_overrides(self) -> None:
        self.set_preset(self.preset_name)

    def export_json(self) -> str:
        return json.dumps({"format": "vrcgm-theme", "version": 1, "name": self.preset_name,
                           "tokens": self.tokens}, ensure_ascii=False, indent=2)

    def import_json(self, text: str, name: str | None = None) -> str:
        data = json.loads(text)
        tokens = data.get("tokens") if isinstance(data, dict) else None
        if not isinstance(tokens, dict):
            raise ValueError(tr("theme.err.invalid"))
        clean = {k: v for k, v in tokens.items()
                 if (k in COLOR_TOKENS and QColor(str(v)).isValid()) or k in DEFAULT_LAYOUT}
        name = name or str(data.get("name") or "Importiertes Theme")
        if name in PRESETS:
            name += " (importiert)"
        if self.db:
            self.db.save_theme(name, clean)
        self.set_preset(name)
        return name

    def save_current_as(self, name: str) -> None:
        if self.db:
            self.db.save_theme(name, dict(self.tokens))
        self.set_preset(name)

    # ---------------------------------------------------------------- Zugriff
    def c(self, token: str) -> QColor:
        return QColor(self.tokens.get(token, "#ff00ff"))

    def hex(self, token: str) -> str:
        return self.tokens.get(token, "#ff00ff")

    def soft(self, token: str, alpha: float = 0.16) -> QColor:
        col = self.c(token)
        col.setAlphaF(alpha)
        return col

    @property
    def radius(self) -> int:
        return int(self.tokens.get("radius", 10))

    @property
    def font_size(self) -> int:
        return int(self.tokens.get("font_size", 13))

    def is_dark(self) -> bool:
        return self.c("bg").lightness() < 128

    def stylesheet(self) -> str:
        t = self.tokens
        fs = self.font_size
        r = self.radius
        return QSS.substitute(
            **{k: t[k] for k in COLOR_TOKENS}, font_family=t.get("font_family", "Segoe UI"),
            check_icon=self._check_icon(),
            fs=fs, fs_small=max(10, fs - 2), fs_h1=fs + 9, fs_h2=fs + 3, r=r, r_small=max(4, r - 3),
            accent_soft=_rgba(t["accent"], 0.22), border_strong=_mix(t["border"], t["text"], 0.25))

    def _check_icon(self) -> str:
        """Häkchen für Checkboxen in der aktuellen Kontrastfarbe (QSS kann SVG-Farben nicht umfärben)."""
        if QApplication.instance() is None:
            return ""
        import tempfile
        from pathlib import Path

        from .icons import pixmap
        color = self.hex("accent_text")
        path = Path(tempfile.gettempdir()) / "vrcgm-ui" / f"check-{color.lstrip('#')}.png"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            pm = pixmap("check", color, 14, stroke=3)
            pm.save(str(path), "PNG")
        return path.as_posix()

    def apply(self) -> None:
        app = QApplication.instance()
        if app:
            f = QFont(self.tokens.get("font_family", "Segoe UI"))
            f.setPixelSize(self.font_size)
            app.setFont(f)
            app.setStyleSheet(self.stylesheet())
        self.changed.emit()


_manager: ThemeManager | None = None


def theme() -> ThemeManager:
    global _manager
    if _manager is None:
        _manager = ThemeManager()
    return _manager


def set_theme_manager(m: ThemeManager) -> None:
    global _manager
    _manager = m
