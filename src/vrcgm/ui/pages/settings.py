"""Einstellungen: Darstellung (live), Aktualisierung, Daten (Export/Import/Cache), Über."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QLineEdit,
                               QSpinBox, QStackedWidget, QWidget)

from ... import APP_NAME, CONTACT, __version__, crash, i18n
from ...i18n import tr
from ...storage import paths
from ...storage.backup import EXTENSION, BackupError, export_backup, import_backup
from .. import anim
from ..images import images
from ..theme import EDITABLE_TOKENS, PRESETS, preset_display_name, theme
from ..widgets import (Button, ColorButton, KVGrid, SectionCard, Segmented, confirm, hbox, label, scroll_wrap,
                       vbox)
from .base import Page


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


FONT_SIZES = (("small", 12), ("normal", 13), ("large", 15), ("xlarge", 17))


class SettingsPage(Page):
    key = "settings"
    needs_group = False

    def __init__(self, ctx):
        super().__init__(ctx, tr("nav.settings"))
        self.tabs = Segmented([tr("set.tab.appearance"), tr("set.tab.refresh"), tr("set.tab.data"), tr("set.tab.about")])
        self.root.addWidget(self.tabs)
        self.stack = QStackedWidget()
        self.tabs.changed.connect(self.stack.setCurrentIndex)
        self.root.addWidget(self.stack, 1)
        for build in (self._appearance, self._refresh, self._data, self._about):
            w = QWidget()
            lay = vbox(spacing=16)
            w.setLayout(lay)
            build(lay)
            lay.addStretch(1)
            self.stack.addWidget(scroll_wrap(w))
        theme().changed.connect(self._sync_appearance)

    def on_show(self, arg=None) -> None:
        self._sync_appearance()
        self._update_data_info()

    # ================================================================ Darstellung
    def _appearance(self, lay) -> None:
        t = theme()
        # ---- Sprache
        langc = SectionCard(tr("set.language"))
        self.lang = QComboBox()
        self.lang.setMinimumWidth(240)
        self.lang.addItem(tr("set.language_auto"), "")
        for code, name in i18n.languages().items():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(self.ctx.settings.get("language") or "")))
        self.lang.currentIndexChanged.connect(self._language_changed)
        self.restart_btn = Button(tr("set.restart_now"), "refresh-cw", "primary")
        self.restart_btn.clicked.connect(lambda: self.window().request_restart())
        self.restart_note = label(tr("set.language_restart"), muted=True, wrap=True)
        self.restart_btn.setVisible(False)
        self.restart_note.setVisible(False)
        langc.body.addLayout(hbox(self.lang, self.restart_btn, "stretch"))
        langc.body.addWidget(self.restart_note)
        lay.addWidget(langc)

        presets = SectionCard(tr("set.theme"))
        self.preset = QComboBox()
        self.preset.setMinimumWidth(240)
        self.preset.currentIndexChanged.connect(self._preset_changed)
        self.delete_theme = Button(tr("set.theme_delete"), "trash-2", "subtle-danger")
        self.delete_theme.clicked.connect(self._delete_theme)
        presets.body.addLayout(hbox(self.preset, self.delete_theme, "stretch"))
        save_as = Button(tr("set.theme_save_as"), "save")
        exp = Button(tr("set.theme_export"), "download")
        imp = Button(tr("set.theme_import"), "upload")
        reset = Button(tr("set.theme_reset"), "refresh-cw")
        save_as.clicked.connect(self._save_as)
        exp.clicked.connect(self._export_theme)
        imp.clicked.connect(self._import_theme)
        reset.clicked.connect(lambda: theme().reset_overrides())
        presets.body.addLayout(hbox(save_as, exp, imp, reset, "stretch"))
        lay.addWidget(presets)

        colors = SectionCard(tr("set.colors"))
        colors.body.addWidget(label(tr("set.colors_hint"), muted=True, wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self.color_buttons: dict[str, ColorButton] = {}
        # Spalten: Name | Farbe | Abstand | Name | Farbe | Abstand | Name | Farbe | Rest
        for i, tok in enumerate(EDITABLE_TOKENS):
            btn = ColorButton(t.hex(tok), tr("token." + tok))
            btn.color_changed.connect(lambda c, k=tok: theme().set_token(k, c))
            self.color_buttons[tok] = btn
            col = (i % 3) * 3
            grid.addWidget(label(tr("token." + tok)), i // 3, col)
            grid.addWidget(btn, i // 3, col + 1)
        grid.setColumnMinimumWidth(2, 36)
        grid.setColumnMinimumWidth(5, 36)
        grid.setColumnStretch(8, 1)
        colors.body.addLayout(grid)
        lay.addWidget(colors)

        layout = SectionCard(tr("set.layout"))
        self.font_size = QComboBox()
        self.font_size.setMinimumWidth(200)
        for key, px in FONT_SIZES:
            self.font_size.addItem(f"{tr('set.font.' + key)}  ({px} px)", px)
        self.font_size.currentIndexChanged.connect(self._font_size_changed)
        self.anim = QCheckBox(tr("set.animations"))
        self.anim.setChecked(bool(self.ctx.settings.get("animations")))
        self.anim.toggled.connect(lambda on: self.ctx.settings.set("animations", on))
        self.reduce_note = label(tr("set.reduce_motion"), muted=True, wrap=True)
        self.reduce_note.setVisible(anim.system_reduce_motion())
        layout.body.addLayout(hbox(label(tr("set.font_size")), self.font_size, "stretch"))
        layout.body.addWidget(self.anim)
        layout.body.addWidget(self.reduce_note)
        lay.addWidget(layout)
        self._sync_appearance()

    def _language_changed(self) -> None:
        code = self.lang.currentData() or ""
        self.ctx.settings.set("language", code)
        effective = code or i18n.detect_system_language()
        changed = effective != i18n.current()
        self.restart_btn.setVisible(changed)
        self.restart_note.setVisible(changed)

    def _sync_appearance(self) -> None:
        t = theme()
        self.preset.blockSignals(True)
        self.preset.clear()
        for name in t.all_presets():
            self.preset.addItem(preset_display_name(name) + ("" if name in PRESETS else "  ★"), name)
        self.preset.setCurrentIndex(max(0, self.preset.findData(t.preset_name)))
        self.preset.blockSignals(False)
        self.delete_theme.setEnabled(t.preset_name not in PRESETS)
        for tok, btn in self.color_buttons.items():
            btn.set_color(t.hex(tok))
        self.font_size.blockSignals(True)
        idx = self.font_size.findData(t.font_size)
        if idx < 0:  # früher frei gewählte Größe weiter anzeigen
            self.font_size.addItem(f"{t.font_size} px", t.font_size)
            idx = self.font_size.count() - 1
        self.font_size.setCurrentIndex(idx)
        self.font_size.blockSignals(False)

    def _font_size_changed(self) -> None:
        px = self.font_size.currentData()
        if px and px != theme().font_size:
            theme().set_token("font_size", px)

    def _preset_changed(self) -> None:
        name = self.preset.currentData()
        if name and name != theme().preset_name:
            theme().set_preset(name)

    def _save_as(self) -> None:
        from ..widgets import ask_text
        name = ask_text(self, tr("set.theme_save_as"), tr("set.theme_name"), multiline=False, required=True)
        if name:
            theme().save_current_as(name)
            self.ctx.toast(tr("set.theme_saved", name=name), "success")

    def _delete_theme(self) -> None:
        name = theme().preset_name
        if name in PRESETS or not confirm(self, tr("set.theme_delete"), tr("set.theme_delete_confirm", name=name)):
            return
        self.ctx.db.delete_theme(name)
        theme().set_preset("Dunkel (VRCX)")

    def _export_theme(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("set.theme_export"), f"{theme().preset_name}.json",
                                              "Theme (*.json)")
        if path:
            Path(path).write_text(theme().export_json(), encoding="utf-8")
            self.ctx.toast(tr("set.theme_exported"), "success")

    def _import_theme(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("set.theme_import"), "", "Theme (*.json)")
        if not path:
            return
        try:
            name = theme().import_json(Path(path).read_text(encoding="utf-8"))
            self.ctx.toast(tr("set.theme_imported", name=name), "success")
        except (OSError, ValueError) as exc:
            self.ctx.toast(tr("set.theme_import_failed", error=str(exc)), "error")

    # ================================================================ Aktualisierung
    def _refresh(self, lay) -> None:
        s = self.ctx.settings
        card = SectionCard(tr("set.intervals"))
        card.body.addWidget(label(tr("set.intervals_hint"), muted=True, wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        for i, (key, text) in enumerate((("refresh_dashboard", "set.int.dashboard"),
                                         ("refresh_members", "set.int.members"),
                                         ("refresh_instances", "set.int.instances"),
                                         ("refresh_lists", "set.int.lists"))):
            spin = QSpinBox()
            spin.setRange(0, 3600)
            spin.setSuffix(" s")
            spin.setSpecialValueText(tr("set.int.off"))
            spin.setValue(int(s.get(key)))
            spin.valueChanged.connect(lambda v, k=key: s.set(k, v))
            grid.addWidget(label(tr(text)), i, 0)
            grid.addWidget(spin, i, 1)
        grid.setColumnStretch(2, 1)
        card.body.addLayout(grid)
        lay.addWidget(card)

        auto = SectionCard(tr("set.auto"))
        al = QCheckBox(tr("set.auto_login"))
        al.setChecked(bool(s.get("auto_login")))
        al.toggled.connect(lambda on: s.set("auto_login", on))
        auto.body.addWidget(al)
        delay = QDoubleSpinBox()
        delay.setRange(0.5, 10)
        delay.setSingleStep(0.5)
        delay.setSuffix(" s")
        delay.setValue(float(s.get("mass_ban_delay")))
        delay.valueChanged.connect(lambda v: s.set("mass_ban_delay", v))
        auto.body.addLayout(hbox(label(tr("set.mass_delay")), delay, "stretch"))
        lay.addWidget(auto)

        logc = SectionCard(tr("set.vrchat_log"), "LOCAL")
        self.log_dir = QLineEdit(s.get("vrchat_log_dir") or "")
        self.log_dir.setPlaceholderText(str(self.ctx.watcher.log_dir) + "  " + tr("set.auto_detected"))
        pick = Button(tr("set.choose"), "folder-open")
        pick.clicked.connect(self._pick_log_dir)
        reset = Button(tr("set.auto_detect"), "refresh-cw")
        reset.clicked.connect(lambda: self._set_log_dir(""))
        logc.body.addLayout(hbox(self.log_dir, pick, reset))
        lay.addWidget(logc)

    def _pick_log_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("set.vrchat_log"), str(self.ctx.watcher.log_dir))
        if d:
            self._set_log_dir(d)

    def _set_log_dir(self, d: str) -> None:
        from ...core.logwatcher import default_log_dir
        self.ctx.settings.set("vrchat_log_dir", d)
        self.log_dir.setText(d)
        self.ctx.watcher.set_log_dir(Path(d) if d else default_log_dir())
        self.ctx.toast(tr("set.log_dir_set"), "success")

    # ================================================================ Daten
    def _data(self, lay) -> None:
        db = SectionCard(tr("set.database"), "LOCAL")
        db.body.addWidget(label(tr("set.database_hint"), muted=True, wrap=True))
        exp = Button(tr("set.export_db"), "download", "primary")
        imp = Button(tr("set.import_db"), "upload")
        imp_replace = Button(tr("set.import_replace"), "upload", "subtle-danger")
        exp.clicked.connect(self._export_db)
        imp.clicked.connect(lambda: self._import_db(False))
        imp_replace.clicked.connect(lambda: self._import_db(True))
        db.body.addLayout(hbox(exp, imp, imp_replace, "stretch"))
        backups = Button(tr("set.open_backups"), "folder-open")
        backups.clicked.connect(lambda: open_folder(paths.backups_dir()))
        db.body.addLayout(hbox(backups, label(tr("set.auto_backup"), muted=True), "stretch"))
        lay.addWidget(db)

        cache = SectionCard(tr("set.cache"))
        cache.body.addWidget(label(tr("set.cache_hint"), muted=True, wrap=True))
        self.cache_info = label("", muted=True)
        clear = Button(tr("set.clear_cache"), "trash-2", "subtle-danger")
        clear.clicked.connect(self._clear_cache)
        cache.body.addWidget(self.cache_info)
        self.cache_path = label("", selectable=True, wrap=True)
        cache.body.addLayout(hbox(label(tr("set.cache_location"), muted=True), self.cache_path, "stretch", spacing=8))
        change = Button(tr("set.cache_change"), "folder-open")
        change.clicked.connect(self._change_cache_dir)
        self.cache_default = Button(tr("set.cache_default"), "refresh-cw")
        self.cache_default.clicked.connect(lambda: self._set_cache_dir(""))
        open_cache = Button(tr("set.cache_open"), "folder-open")
        open_cache.clicked.connect(lambda: open_folder(images().cache_dir.parent))
        cache.body.addLayout(hbox(clear, change, self.cache_default, open_cache, "stretch"))
        lay.addWidget(cache)

        folders = SectionCard(tr("set.folders"))
        folders.body.addWidget(KVGrid([(tr("set.data_dir"), str(paths.data_dir())),
                                       (tr("set.logs_dir"), str(paths.logs_dir()))]))
        d1 = Button(tr("set.open_data"), "folder-open")
        d2 = Button(tr("set.open_logs"), "folder-open")
        d1.clicked.connect(lambda: open_folder(paths.data_dir()))
        d2.clicked.connect(lambda: open_folder(paths.logs_dir()))
        folders.body.addLayout(hbox(d1, d2, "stretch"))
        lay.addWidget(folders)

        crashc = SectionCard(tr("set.crash"))
        crashc.body.addWidget(label(tr("set.crash_hint"), muted=True, wrap=True))
        self.crash_info = label("", muted=True)
        open_crash = Button(tr("set.crash_open"), "folder-open")
        open_crash.clicked.connect(lambda: open_folder(paths.logs_dir() / "crash"))
        copy_crash = Button(tr("set.crash_copy_latest"), "copy")
        copy_crash.clicked.connect(self._copy_latest_crash)
        crashc.body.addLayout(hbox(self.crash_info, "stretch", copy_crash, open_crash))
        lay.addWidget(crashc)

        acc = SectionCard(tr("set.accounts"))
        acc.body.addWidget(label(tr("set.accounts_hint"), muted=True, wrap=True))
        forget = Button(tr("set.forget_session"), "log-out", "subtle-danger")
        forget.clicked.connect(self._forget)
        acc.body.addLayout(hbox(forget, "stretch"))
        lay.addWidget(acc)

    def _update_data_info(self) -> None:
        try:
            mb = images().disk_usage() / 1_000_000
        except OSError:
            mb = 0
        self.cache_info.setText(tr("set.cache_size", mb=f"{mb:.1f}"))
        self.cache_path.setText(str(images().cache_dir.parent))
        self.cache_default.setVisible(bool(self.ctx.settings.get("cache_dir")))
        rep = crash.reporter()
        reports = rep.reports() if rep else []
        self.crash_info.setText(tr("set.crash_count", n=len(reports)) +
                                (f" · {reports[0].name}" if reports else ""))

    def _copy_latest_crash(self) -> None:
        from ..widgets import copy_text
        rep = crash.reporter()
        reports = rep.reports() if rep else []
        if not reports:
            self.ctx.toast(tr("set.crash_none"), "info")
            return
        copy_text(reports[0].read_text(encoding="utf-8", errors="replace"))
        self.ctx.toast(tr("set.crash_copied"), "success")

    def _export_db(self) -> None:
        from datetime import datetime
        name = f"VRCGM-Sicherung-{datetime.now():%Y-%m-%d}{EXTENSION}"
        path, _ = QFileDialog.getSaveFileName(self, tr("set.export_db"), str(Path.home() / "Documents" / name),
                                              f"VRCGM-Sicherung (*{EXTENSION})")
        if not path:
            return
        info = export_backup(self.ctx.db, path)
        self.ctx.toast(tr("set.exported", path=info["path"], n=info["tables"].get("mod_cases", 0)), "success")

    def _import_db(self, replace: bool) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("set.import_db"), str(Path.home() / "Documents"),
                                              f"VRCGM-Sicherung (*{EXTENSION})")
        if not path:
            return
        if replace and not confirm(self, tr("set.import_replace"), tr("set.import_replace_confirm")):
            return
        try:
            res = import_backup(self.ctx.db, path, replace=replace)
        except BackupError as exc:
            self.ctx.toast(str(exc), "error")
            return
        n = res["imported"].get("mod_cases", 0)
        self.ctx.toast(tr("set.imported", n=n, version=res["manifest"].get("app_version", "?")), "success")
        theme().load_from_settings()
        theme().apply()

    def _clear_cache(self) -> None:
        n = images().clear()
        self.ctx.db.clear_user_cache()
        if self.ctx.api:
            self.ctx.api.client.clear_cache()
        self._update_data_info()
        self.ctx.toast(tr("set.cache_cleared", n=n), "success")

    def _change_cache_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, tr("set.cache_change"), str(images().cache_dir.parent.parent))
        if d:
            self._set_cache_dir(d)

    def _set_cache_dir(self, folder: str) -> None:
        target = paths.cache_dir(folder)
        try:
            moved = images().set_cache_dir(target)
        except OSError as exc:
            self.ctx.toast(tr("set.cache_move_failed", error=str(exc)), "error")
            return
        self.ctx.settings.set("cache_dir", folder)
        self._update_data_info()
        self.ctx.toast(tr("set.cache_moved", path=str(target), n=moved), "success")

    def _forget(self) -> None:
        if not self.ctx.logged_in or not confirm(self, tr("set.forget_session"), tr("set.forget_confirm")):
            return
        self.ctx.logout(forget=True)

    # ================================================================ Über
    def _about(self, lay) -> None:
        card = SectionCard(APP_NAME)
        card.body.addWidget(KVGrid([(tr("set.version"), __version__),
                                    (tr("set.python"), sys.version.split()[0]),
                                    (tr("set.db_format"), f"SQLite (vrcgm.db) · Export {EXTENSION}")]))
        gh = Button(tr("set.about_github"), "external-link")
        gh.setToolTip(CONTACT)
        gh.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(CONTACT)))
        card.body.addLayout(hbox(label(tr("set.about_dev"), muted=True), label(CONTACT, selectable=True),
                                 "stretch", gh, spacing=8))
        card.body.addWidget(label(tr("set.about_api"), muted=True, wrap=True))
        card.body.addWidget(label(tr("set.about_icons"), muted=True, wrap=True))
        lay.addWidget(card)

        # ---- Updates (GitHub Releases)
        from ... import updater
        upd = SectionCard(tr("upd.section"))
        upd.body.addWidget(label(tr("upd.section_hint"), muted=True, wrap=True))
        auto = QCheckBox(tr("upd.auto"))
        auto.setChecked(bool(self.ctx.settings.get("auto_update")))
        auto.toggled.connect(lambda on: self.window().updates.set_auto(on))
        upd.body.addWidget(auto)
        self.upd_status = label("", muted=True, wrap=True)
        upd.body.addWidget(self.upd_status)
        check = Button(tr("upd.check_now"), "refresh-cw")
        check.clicked.connect(lambda: self.window().updates.check(manual=True))
        self.upd_install = Button(tr("upd.install_now"), "download", "primary")
        self.upd_install.clicked.connect(lambda: self.window().updates.prompt(force=True))
        page = Button(tr("upd.open_page"), "external-link")
        page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(updater.RELEASES_PAGE)))
        upd.body.addLayout(hbox(check, self.upd_install, page, "stretch"))
        lay.addWidget(upd)
        self.upd_install.setVisible(False)
        QTimer.singleShot(0, self._bind_updates)

    def _bind_updates(self) -> None:
        mgr = getattr(self.window(), "updates", None)
        if mgr is None:
            return
        def show(text: str) -> None:
            self.upd_status.setText(text or tr("upd.idle", version=__version__))
            self.upd_install.setVisible(mgr.ready_path is not None)
        mgr.status_changed.connect(show)
        show(mgr.status)
