"""Reusable dialogs: a quick form builder, a signature pad, and a results table."""
from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPlainTextEdit, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)


class FormDialog(QDialog):
    """Build a simple form from field specs:
    (key, label, kind, default, extra) where kind is text|multiline|password|int|float|bool|choice|color|file|files|dir|info.
    """

    def __init__(self, title: str, fields: list[tuple], parent=None, intro: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        if intro:
            lab = QLabel(intro)
            lab.setWordWrap(True)
            lab.setStyleSheet("color:#555")
            lay.addWidget(lab)
        form = QFormLayout()
        lay.addLayout(form)
        self.getters = {}
        for spec in fields:
            key, label, kind = spec[0], spec[1], spec[2]
            default = spec[3] if len(spec) > 3 else None
            extra = spec[4] if len(spec) > 4 else None
            w, get = self._make(kind, default, extra)
            form.addRow(label, w)
            if get:
                self.getters[key] = get
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _make(self, kind, default, extra):
        if kind in ("text", "password"):
            w = QLineEdit("" if default is None else str(default))
            if kind == "password":
                w.setEchoMode(QLineEdit.Password)
            if extra:
                w.setPlaceholderText(extra)
            return w, w.text
        if kind == "multiline":
            w = QPlainTextEdit("" if default is None else str(default))
            w.setMinimumHeight(90)
            return w, w.toPlainText
        if kind == "int":
            w = QSpinBox()
            lo, hi = extra or (-100000, 100000)
            w.setRange(lo, hi)
            w.setValue(int(default or 0))
            return w, w.value
        if kind == "float":
            w = QDoubleSpinBox()
            lo, hi = extra or (0, 10000)
            w.setRange(lo, hi)
            w.setDecimals(2)
            w.setValue(float(default or 0))
            return w, w.value
        if kind == "bool":
            w = QCheckBox(extra or "")
            w.setChecked(bool(default))
            return w, w.isChecked
        if kind == "choice":
            w = QComboBox()
            w.addItems(list(extra))
            if default in extra:
                w.setCurrentText(default)
            return w, w.currentText
        if kind == "color":
            state = {"c": default or "#000000"}
            b = QPushButton()

            def paint():
                b.setText(state["c"])
                b.setStyleSheet(f"background:{state['c']};color:{'#fff' if QColor(state['c']).lightness() < 128 else '#000'}")

            def pick():
                c = QColorDialog.getColor(QColor(state["c"]), self)
                if c.isValid():
                    state["c"] = c.name()
                    paint()

            paint()
            b.clicked.connect(pick)
            return b, lambda: state["c"]
        if kind in ("file", "files", "dir", "savefile"):
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            line = QLineEdit(default or "")
            btn = QPushButton("Browse…")
            h.addWidget(line, 1)
            h.addWidget(btn)

            def browse():
                if kind == "file":
                    p, _ = QFileDialog.getOpenFileName(self, "Choose file", "", extra or "All files (*)")
                elif kind == "savefile":
                    p, _ = QFileDialog.getSaveFileName(self, "Save as", line.text(), extra or "All files (*)")
                elif kind == "files":
                    ps, _ = QFileDialog.getOpenFileNames(self, "Choose files", "", extra or "All files (*)")
                    p = ";".join(ps)
                else:
                    p = QFileDialog.getExistingDirectory(self, "Choose folder")
                if p:
                    line.setText(p)

            btn.clicked.connect(browse)
            return box, line.text
        if kind == "info":
            lab = QLabel(str(default))
            lab.setWordWrap(True)
            return lab, None
        raise ValueError(kind)

    def values(self) -> dict:
        return {k: g() for k, g in self.getters.items()}


def ask(parent, title: str, fields: list[tuple], intro: str = "") -> dict | None:
    d = FormDialog(title, fields, parent, intro)
    return d.values() if d.exec() == QDialog.Accepted else None


class _Pad(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(520, 180)
        self.strokes: list[list[QPointF]] = []
        self.setCursor(Qt.CrossCursor)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.white)
        p.setPen(QPen(QColor("#bbbbbb"), 1, Qt.DashLine))
        p.drawLine(20, self.height() - 40, self.width() - 20, self.height() - 40)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#0d1b5e"), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for s in self.strokes:
            if len(s) > 1:
                path = QPainterPath(s[0])
                for pt in s[1:]:
                    path.lineTo(pt)
                p.drawPath(path)

    def mousePressEvent(self, e):
        self.strokes.append([e.position()])
        self.update()

    def mouseMoveEvent(self, e):
        if self.strokes:
            self.strokes[-1].append(e.position())
            self.update()

    def clear(self):
        self.strokes = []
        self.update()

    def to_png(self) -> bytes | None:
        pts = [pt for s in self.strokes for pt in s]
        if len(pts) < 2:
            return None
        xs, ys = [p.x() for p in pts], [p.y() for p in pts]
        pad = 8
        x0, y0, x1, y1 = min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad
        scale = 3
        img = QImage(int((x1 - x0) * scale), int((y1 - y0) * scale), QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(scale, scale)
        p.translate(-x0, -y0)
        p.setPen(QPen(QColor("#0d1b5e"), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for s in self.strokes:
            if len(s) > 1:
                path = QPainterPath(s[0])
                for pt in s[1:]:
                    path.lineTo(pt)
                p.drawPath(path)
        p.end()
        return qimage_png(img)


def qimage_png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


class SignatureDialog(QDialog):
    """Draw, type, or pick an image for a visible signature. Result: PNG bytes in self.png."""

    def __init__(self, parent=None, saved_png: bytes | None = None):
        super().__init__(parent)
        from ..core.sign import typed_signature_png
        self._typed = typed_signature_png
        self.setWindowTitle("Your signature")
        self.png: bytes | None = None
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        if saved_png:
            w = QWidget()
            v = QVBoxLayout(w)
            lab = QLabel()
            pm = QPixmap()
            pm.loadFromData(saved_png)
            lab.setPixmap(pm.scaledToHeight(90, Qt.SmoothTransformation))
            lab.setStyleSheet("background:#ffffff; border-radius:10px; padding:8px;")
            v.addWidget(QLabel("Use your saved signature:"))
            v.addWidget(lab)
            v.addStretch()
            self.tabs.addTab(w, "Saved")
            self._saved = saved_png
        else:
            self._saved = None
        # Draw
        dw = QWidget()
        dv = QVBoxLayout(dw)
        self.pad = _Pad()
        clear = QPushButton("Clear")
        clear.clicked.connect(self.pad.clear)
        dv.addWidget(QLabel("Sign with your mouse, pen or finger:"))
        dv.addWidget(self.pad)
        dv.addWidget(clear, alignment=Qt.AlignRight)
        self.tabs.addTab(dw, "Draw")
        # Type
        tw = QWidget()
        tv = QVBoxLayout(tw)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Type your name")
        self.preview = QLabel()
        self.preview.setMinimumHeight(110)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("background:#ffffff; border-radius:10px;")  # signature "paper" in any theme
        self.name.textChanged.connect(self._update_preview)
        tv.addWidget(self.name)
        tv.addWidget(self.preview)
        tv.addStretch()
        self.tabs.addTab(tw, "Type")
        # Image
        iw = QWidget()
        iv = QVBoxLayout(iw)
        self.img_path = QLineEdit()
        b = QPushButton("Choose image…")
        b.clicked.connect(lambda: self.img_path.setText(
            QFileDialog.getOpenFileName(self, "Signature image", "", "Images (*.png *.jpg *.jpeg *.bmp)")[0]))
        iv.addWidget(QLabel("A scan or photo of your signature (PNG with a transparent background looks best):"))
        iv.addWidget(self.img_path)
        iv.addWidget(b)
        iv.addStretch()
        self.tabs.addTab(iw, "Image")
        self.remember = QCheckBox("Save this signature for next time")
        self.remember.setChecked(True)
        lay.addWidget(self.remember)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _update_preview(self, text):
        if text.strip():
            pm = QPixmap()
            pm.loadFromData(self._typed(text))
            self.preview.setPixmap(pm.scaledToHeight(80, Qt.SmoothTransformation))
        else:
            self.preview.clear()

    def _ok(self):
        tab = self.tabs.tabText(self.tabs.currentIndex())
        if tab == "Saved":
            self.png = self._saved
        elif tab == "Draw":
            self.png = self.pad.to_png()
        elif tab == "Type":
            self.png = self._typed(self.name.text()) if self.name.text().strip() else None
        else:
            p = self.img_path.text()
            self.png = open(p, "rb").read() if p else None
        if self.png:
            self.accept()


class TableDialog(QDialog):
    def __init__(self, title: str, headers: list[str], rows: list[list], parent=None, intro: str = "",
                 colors: dict[int, str] | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 420)
        lay = QVBoxLayout(self)
        if intro:
            lab = QLabel(intro)
            lab.setWordWrap(True)
            lay.addWidget(lab)
        t = QTableWidget(len(rows), len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setStretchLastSection(True)
        t.setWordWrap(True)
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                it = QTableWidgetItem(str(v))
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                if colors and r in colors:
                    it.setBackground(QColor(colors[r]))
                t.setItem(r, c, it)
        t.resizeRowsToContents()
        lay.addWidget(t)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)
