"""Erzeugt das App-Icon (assets/app.ico) aus einem Lucide-Symbol – wird von build.ps1 aufgerufen,
falls das Icon fehlt."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QByteArray, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

TOP, BOTTOM, GLYPH = "#8b5cf6", "#5b21b6", "#ffffff"


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(TOP))
    g.setColorAt(1, QColor(BOTTOM))
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * 0.22, size * 0.22)
    p.fillPath(path, g)
    svg = (ROOT / "src/vrcgm/assets/icons/shield-check.svg").read_text(encoding="utf-8")
    svg = svg.replace("currentColor", GLYPH).replace('stroke-width="2"', 'stroke-width="2.2"')
    m = size * 0.2
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(m, m, size - 2 * m, size - 2 * m))
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    from PySide6.QtCore import QBuffer, QIODevice
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def write_ico(path: Path, sizes=(16, 20, 24, 32, 40, 48, 64, 128, 256)) -> None:
    """ICO-Datei mit PNG-komprimierten Einträgen in mehreren Größen."""
    import struct
    images = [(s, png_bytes(render(s))) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, data = b"", b""
    for s, png in images:
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(png), offset + len(data))
        data += png
    path.write_bytes(header + entries + data)


def main() -> None:
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    out = ROOT / "src/vrcgm/assets/app.ico"
    write_ico(out)
    render(256).save(str(out.with_suffix(".png")))
    print("Icon erzeugt:", out)


if __name__ == "__main__":
    main()
