"""Bild-Lader mit Festplatten- und Speicher-Cache. Netzwerk läuft nie im UI-Thread."""
from __future__ import annotations

import hashlib
import logging
from collections import OrderedDict
from pathlib import Path
from typing import Callable

import httpx
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QImage

from .. import USER_AGENT

log = logging.getLogger(__name__)
MAX_EDGE = 640


class _Signals(QObject):
    done = Signal(str, QImage)


class _Job(QRunnable):
    def __init__(self, loader: "ImageLoader", url: str):
        super().__init__()
        self.loader, self.url = loader, url

    @Slot()
    def run(self) -> None:
        img = QImage()
        try:
            path = self.loader.disk_path(self.url)
            data = path.read_bytes() if path.exists() else None
            if data is None:
                data = self.loader.fetch(self.url)
                if data:
                    try:
                        path.write_bytes(data)
                    except OSError:
                        pass
            if data:
                img.loadFromData(data)
                if not img.isNull() and max(img.width(), img.height()) > MAX_EDGE:
                    img = img.scaled(MAX_EDGE, MAX_EDGE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        except Exception as exc:  # noqa: BLE001 - Bilder sind optional
            log.debug("Image not loaded: %s", type(exc).__name__)
        self.loader._signals.done.emit(self.url, img)


class ImageLoader(QObject):
    loaded = Signal(str, QImage)

    def __init__(self, cache_dir: Path):
        super().__init__()
        self.cache_dir = Path(cache_dir) / "img"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.client_getter: Callable[[], object | None] = lambda: None
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(4)
        self._mem: OrderedDict[str, QImage] = OrderedDict()
        self._pending: set[str] = set()
        self._failed: set[str] = set()
        self._signals = _Signals()
        self._signals.done.connect(self._on_done)
        self._http = httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": USER_AGENT})

    def disk_path(self, url: str) -> Path:
        return self.cache_dir / hashlib.sha1(url.encode("utf-8")).hexdigest()

    def fetch(self, url: str) -> bytes:
        client = self.client_getter()
        if client is not None:  # eigener Client: Cookie nur an vrchat.cloud/.com, nie ans CDN
            return client.fetch_bytes(url)
        r = self._http.get(url)  # ohne Login: nie mit Cookies
        r.raise_for_status()
        return r.content

    def get(self, url: str) -> QImage | None:
        """Sofort aus dem Speicher oder ``None`` (dann wird geladen und ``loaded`` gesendet)."""
        if not url:
            return None
        img = self._mem.get(url)
        if img is not None:
            self._mem.move_to_end(url)
            return img
        if url not in self._pending and url not in self._failed:
            self._pending.add(url)
            self.pool.start(_Job(self, url))
        return None

    def _on_done(self, url: str, img: QImage) -> None:
        self._pending.discard(url)
        if img.isNull():
            self._failed.add(url)
            return
        self._mem[url] = img
        while len(self._mem) > 600:
            self._mem.popitem(last=False)
        self.loaded.emit(url, img)

    def clear(self) -> int:
        self._mem.clear()
        self._failed.clear()
        n = 0
        for f in self.cache_dir.glob("*"):
            try:
                f.unlink()
                n += 1
            except OSError:
                pass
        return n

    def set_cache_dir(self, cache_dir: Path) -> int:
        """Cache-Ordner wechseln; vorhandene Bilder werden mitgenommen. Gibt die Anzahl verschobener Dateien zurück."""
        import shutil
        new = Path(cache_dir) / "img"
        new.mkdir(parents=True, exist_ok=True)
        moved = 0
        if new.resolve() != self.cache_dir.resolve():
            for f in self.cache_dir.glob("*"):
                try:
                    shutil.move(str(f), str(new / f.name))
                    moved += 1
                except OSError:
                    pass
            try:
                self.cache_dir.rmdir()  # nur wenn leer
            except OSError:
                pass
        self.cache_dir = new
        return moved

    def disk_usage(self) -> int:
        return sum(f.stat().st_size for f in self.cache_dir.glob("*") if f.is_file())


_loader: ImageLoader | None = None


def images() -> ImageLoader:
    assert _loader is not None, "ImageLoader nicht initialisiert"
    return _loader


def init_images(cache_dir: Path) -> ImageLoader:
    global _loader
    _loader = ImageLoader(cache_dir)
    return _loader
