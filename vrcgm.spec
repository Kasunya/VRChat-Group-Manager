# PyInstaller-Spezifikation (onedir, ohne Konsole). Wird von build.ps1 aufgerufen.
# Ergebnis: dist\VRChatGroupManager\VRChatGroupManager.exe – keine .py/.bat-Dateien, nur kompilierter Code.
import os

ROOT = os.path.abspath(SPECPATH)
SRC = os.path.join(ROOT, "src")
ICON = os.path.join(SRC, "vrcgm", "assets", "app.ico")
VERSION_FILE = os.environ.get("VRCGM_VERSION_FILE", os.path.join(ROOT, "build", "version_info.txt"))
EXE_NAME = os.environ.get("VRCGM_EXE_NAME", "VRChatGroupManager")  # Beta: VRChatGroupManagerBeta

a = Analysis(
    [os.path.join(SRC, "vrcgm", "__main__.py")],
    pathex=[SRC],
    datas=[(os.path.join(SRC, "vrcgm", "assets"), os.path.join("vrcgm", "assets"))],
    hiddenimports=["vrcgm.i18n.de", "vrcgm.i18n.en"],
    excludes=["tkinter", "unittest", "pydoc", "test", "lib2to3", "PySide6.QtNetwork", "PySide6.QtQml",
              "PySide6.QtQuick", "PySide6.QtOpenGL", "PySide6.QtPdf", "PySide6.QtDBus", "PySide6.QtTest",
              "PySide6.QtSql", "PySide6.QtXml", "PySide6.QtConcurrent", "PySide6.QtDesigner"],
    noarchive=False,
    optimize=1,
)
# Nicht benötigt: Software-OpenGL (20 MB) – die App zeichnet ausschließlich mit QPainter/Raster.
UNUSED = ("opengl32sw.dll",)
a.binaries = [b for b in a.binaries if os.path.basename(b[0]).lower() not in UNUSED]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=EXE_NAME,
    icon=ICON,
    version=VERSION_FILE if os.path.exists(VERSION_FILE) else None,
    console=False,
    disable_windowed_traceback=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name=EXE_NAME, upx=False)
