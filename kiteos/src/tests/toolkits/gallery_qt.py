#!/usr/bin/python3
"""The toolkit gallery for Qt: the same controls as gallery_gtk.py, so the
two can be put side by side (tests/toolkits/README.md).

    gallery_qt.py 5|6 [--more] [--menu] [--combo] [--dialog] [--tip]

--more: the second page, with the controls fewer apps have.
"""
import sys

V = sys.argv[1] if len(sys.argv) > 1 else "6"
if V == "5":
    from PyQt5 import QtCore, QtGui, QtWidgets as W
    QAction = W.QAction
else:
    from PyQt6 import QtCore, QtGui, QtWidgets as W
    QAction = QtGui.QAction
Qt = QtCore.Qt
H, VERT = Qt.Orientation.Horizontal, Qt.Orientation.Vertical

app = W.QApplication(sys.argv[:1])
app.setApplicationName("gallery-qt" + V)
win = W.QMainWindow()
win.setWindowTitle("Qt %s gallery" % V)

mb = win.menuBar()
file_menu = mb.addMenu("&File")
for text, key in (("&New", "Ctrl+N"), ("&Open...", "Ctrl+O"), ("&Save", "Ctrl+S")):
    a = file_menu.addAction(text)
    a.setShortcut(key)
file_menu.actions()[2].setEnabled(False)
file_menu.addSeparator()
a = file_menu.addAction("Word &wrap")
a.setCheckable(True)
a.setChecked(True)
a = file_menu.addAction("Status &bar")
a.setCheckable(True)
file_menu.addMenu("Recent &files").addAction("None")
file_menu.addSeparator()
file_menu.addAction("&Quit").setShortcut("Ctrl+Q")
for name in ("&Edit", "&View", "&Help"):
    mb.addMenu(name).addAction("Nothing")

tb = win.addToolBar("Main")
tb.setMovable(False)
for icon in ("document-new", "document-open", "document-save"):
    tb.addAction(QAction(QtGui.QIcon.fromTheme(icon), icon, win))
tb.addSeparator()
bold = QAction(QtGui.QIcon.fromTheme("format-text-bold"), "Bold", win)
bold.setCheckable(True)
bold.setChecked(True)
tb.addAction(bold)

centre = W.QWidget()
win.setCentralWidget(centre)
root = W.QVBoxLayout(centre)
tabs = W.QTabWidget()
root.addWidget(tabs)
page = W.QWidget()
tabs.addTab(page, "Controls")
more = W.QWidget()
tabs.addTab(more, "Second")
tabs.addTab(W.QWidget(), "Third")
grid = W.QGridLayout(page)
left, right = W.QVBoxLayout(), W.QVBoxLayout()
grid.addLayout(left, 0, 0)
grid.addLayout(right, 0, 1)


def row(box, *widgets):
    r = W.QHBoxLayout()
    for w in widgets:
        r.addWidget(w)
    r.addStretch(1)
    box.addLayout(r)


normal, default, off = W.QPushButton("Button"), W.QPushButton("Default"), W.QPushButton("Disabled")
default.setDefault(True)
off.setEnabled(False)
toggle = W.QPushButton("On")
toggle.setCheckable(True)
toggle.setChecked(True)
row(left, normal, default, off, toggle)
entry = W.QLineEdit("Text field")
ghost = W.QLineEdit()
ghost.setPlaceholderText("Placeholder")
row(left, entry, ghost)
combo = W.QComboBox()
combo.addItems(["Combo box", "Second", "Third"])
edit_combo = W.QComboBox()
edit_combo.setEditable(True)
edit_combo.addItems(["Editable", "Second"])
spin = W.QSpinBox()
spin.setValue(42)
row(left, combo, edit_combo, spin)
c1, c2, c3 = W.QCheckBox("Ticked"), W.QCheckBox("Clear"), W.QCheckBox("Partly")
c1.setChecked(True)
c3.setTristate(True)
c3.setCheckState(Qt.CheckState.PartiallyChecked)
c4 = W.QCheckBox("Disabled")
c4.setEnabled(False)
c4.setChecked(True)
row(left, c1, c2, c3, c4)
r1, r2, r3 = W.QRadioButton("Chosen"), W.QRadioButton("Not chosen"), W.QRadioButton("Disabled")
r1.setChecked(True)
r3.setEnabled(False)
row(left, r1, r2, r3)
slider = W.QSlider(H)
slider.setValue(40)
left.addWidget(slider)
bar = W.QProgressBar()
bar.setValue(60)
left.addWidget(bar)
box = W.QGroupBox("Group")
b = W.QVBoxLayout(box)
b.addWidget(W.QLabel("A label in a group"))
b.addWidget(W.QLabel('<a href="x">A link</a>'))
left.addWidget(box)
left.addStretch(1)

tree = W.QTreeWidget()
tree.setHeaderLabels(["Name", "Size"])
for i in range(3):
    it = W.QTreeWidgetItem(tree, ["Folder %d" % (i + 1), ""])
    for j in range(3):
        W.QTreeWidgetItem(it, ["File %d" % (j + 1), "%d KB" % (12 * (j + 1))])
tree.expandItem(tree.topLevelItem(0))
tree.setCurrentItem(tree.topLevelItem(0).child(1))
right.addWidget(tree)
text = W.QPlainTextEdit("\n".join("Line %d of a longer text" % i for i in range(1, 25)))
right.addWidget(text)

# the second page
two = W.QHBoxLayout(more)
a, b = W.QVBoxLayout(), W.QVBoxLayout()
two.addLayout(a)
two.addLayout(b)
table = W.QTableWidget(3, 3)
table.setHorizontalHeaderLabels(["One", "Two", "Three"])
table.setAlternatingRowColors(True)
for r in range(3):
    for c in range(3):
        table.setItem(r, c, W.QTableWidgetItem("%d, %d" % (r + 1, c + 1)))
table.setCurrentCell(1, 1)
a.addWidget(table)
words = W.QListWidget()
for name in ("folder", "text-x-generic", "audio-x-generic"):
    words.addItem(W.QListWidgetItem(QtGui.QIcon.fromTheme(name), name))
words.setCurrentRow(1)
a.addWidget(words)
tall = W.QHBoxLayout()
up = W.QSlider(VERT)
up.setValue(70)
marks = W.QSlider(H)
marks.setValue(30)
marks.setTickPosition(W.QSlider.TickPosition.TicksBelow)
dial = W.QDial()
for w in (up, marks, dial):
    tall.addWidget(w)
a.addLayout(tall)
date = W.QDateEdit(QtCore.QDate(2026, 12, 17))
small = W.QSpinBox()
small.setFixedWidth(56)
small.setValue(7)
row(b, date, small)
split = W.QToolButton()
split.setText("Split")
split.setPopupMode(W.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
split.setMenu(W.QMenu(split))
drop = W.QPushButton("Menu")
drop.setMenu(W.QMenu(drop))
flat = W.QPushButton("Flat")
flat.setFlat(True)
row(b, split, drop, flat)
busy = W.QProgressBar()
busy.setRange(0, 0)
b.addWidget(busy)
long = W.QProgressBar()
long.setValue(45)
long.setFormat("Copying 12 of 40 files, 3 minutes left - %p%")
b.addWidget(long)
tick = W.QGroupBox("Group with a switch")
tick.setCheckable(True)
W.QVBoxLayout(tick).addWidget(W.QLineEdit("Inside"))
b.addWidget(tick)
side = W.QTabWidget()
side.setTabPosition(W.QTabWidget.TabPosition.West)
side.addTab(W.QLabel("Tabs at the side"), "A")
side.addTab(W.QWidget(), "B")
b.addWidget(side)
area = W.QScrollArea()
area.setWidgetResizable(True)
area.setWidget(W.QLabel("A scroll area in a tab"))
b.addWidget(area)
line = W.QFrame()
line.setFrameShape(W.QFrame.Shape.HLine)
b.addWidget(line)
win.statusBar().showMessage("Status bar")
if "--more" in sys.argv:
    tabs.setCurrentIndex(1)
win.resize(760, 560)
win.show()


def later():
    if "--menu" in sys.argv:
        file_menu.popup(mb.mapToGlobal(QtCore.QPoint(0, mb.height())))
        file_menu.setActiveAction(file_menu.actions()[1])
    if "--combo" in sys.argv:
        combo.showPopup()
    if "--tip" in sys.argv:
        W.QToolTip.showText(normal.mapToGlobal(QtCore.QPoint(10, 20)), "A tool tip with a few words", normal)
    if "--dialog" in sys.argv:
        m = W.QMessageBox(win)
        m.setIcon(W.QMessageBox.Icon.Warning)
        m.setText("Save your changes?")
        m.setInformativeText("If you don't, they are lost.")
        m.setStandardButtons(W.QMessageBox.StandardButton.Save | W.QMessageBox.StandardButton.Discard
                             | W.QMessageBox.StandardButton.Cancel)
        m.open()
        app.m = m


QtCore.QTimer.singleShot(500, later)
sys.exit(app.exec())
