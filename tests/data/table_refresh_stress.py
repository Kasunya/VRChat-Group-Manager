import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))
mode = "new"
from PySide6.QtWidgets import QApplication
app = QApplication([])
from pathlib import Path
from vrcgm.ui.images import init_images
init_images(Path(tempfile.mkdtemp()))
from vrcgm.ui.tables import Col, RecordModel, Table
m = RecordModel([Col("n", lambda r: r["n"], 100, sort=lambda r: r["n"]), Col("x", lambda r: r["x"], stretch=True)])
t = Table(m, multi=True); t.resize(400, 600); t.show()
m.set_rows([{"n": i, "x": str(i)} for i in range(60)])
t.sortByColumn(0, t.horizontalHeader().sortIndicatorOrder())
for i in range(200):
    t.selectRow(i % 50)
    t.setCurrentIndex(t.proxy.index(i % 40, 1))
    for r in m.rows: r["n"] = (r["n"] * 7 + 3) % 97   # Sortierwerte ändern sich (wie Timer/Rang)
    if False:  # altes Muster (layoutChanged ohne AboutToBeChanged) stürzte hier ab
        m.layoutChanged.emit()
    else:
        m.refresh()
    app.processEvents()
    t.selected_rows(); t.currentIndex().data()
    t.repaint()
print("survived", mode)
