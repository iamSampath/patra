"""Patra's main window: menus, toolbar, page thumbnails, side panels, and every feature wired up."""
from __future__ import annotations

import os
import sys
import tempfile
import traceback
from pathlib import Path

import pymupdf
from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import (QAction, QActionGroup, QColor, QGuiApplication, QIcon, QImage, QKeySequence, QPainter,
                           QPixmap)
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDockWidget, QFileDialog, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QMessageBox, QProgressDialog, QPushButton, QSpinBox, QStyle,
                               QTableWidget, QTableWidgetItem, QTabWidget, QToolBar, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget, QStackedWidget, QFrame, QToolButton, QGridLayout, QSizePolicy)

from .. import APP_NAME, __version__
from ..core import (annotate, compare, convert, create, edit, forms, ocr, optimize, organize, security, sign,
                    standards)
from .dialogs import SignatureDialog, TableDialog, ask
from .theme import Theme
from .viewer import PageView

PDF_FILTER = "PDF files (*.pdf)"
OPEN_FILTER = ("All supported (*.pdf *.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp *.txt *.html *.htm "
               "*.xps *.epub *.svg *.doc *.docx *.rtf *.odt *.xls *.xlsx *.ods *.ppt *.pptx *.odp);;"
               "PDF files (*.pdf);;All files (*)")
MAX_UNDO = 30

TOOL_ICONS = {
    "hand": "hand-back-right-outline", "select_text": "cursor-text", "highlight": "marker",
    "underline": "format-underline", "strikeout": "format-strikethrough-variant", "note": "note-text-outline",
    "textbox": "comment-text-outline", "rect": "square-outline", "circle": "circle-outline",
    "arrow": "arrow-top-right", "line": "vector-line", "ink": "draw", "stamp": "stamper", "add_text": "format-text",
    "edit_text": "text-box-edit-outline", "add_image": "image-outline", "link": "link-variant",
    "redact": "eye-off-outline", "signature": "signature-freehand", "digital_sign": "certificate-outline",
    "field_text": "form-textbox", "field_checkbox": "checkbox-marked-outline", "field_dropdown": "form-dropdown",
    "measure": "ruler",
}
SHAPE_TOOLS = ("rect", "circle", "arrow", "line")
FIELD_TOOLS = ("field_text", "field_checkbox", "field_dropdown")

TOOL_HINTS = {
    "hand": "Drag to scroll. Ctrl + mouse wheel zooms.",
    "select_text": "Drag over text to copy it.",
    "highlight": "Drag over text to highlight it.", "underline": "Drag over text to underline it.",
    "strikeout": "Drag over text to strike it out.", "note": "Click where the sticky note should go.",
    "textbox": "Drag a box for a comment text box.", "rect": "Drag to draw a rectangle.",
    "circle": "Drag to draw an ellipse.", "arrow": "Drag from start to end to draw an arrow.",
    "line": "Drag to draw a line.", "ink": "Draw freehand with the mouse or a pen.",
    "stamp": "Drag a box (or click) where the stamp goes.",
    "add_text": "Drag a box (or click) where new text goes.",
    "edit_text": "Drag a box around the text you want to change.",
    "add_image": "Drag a box (or click) where the image goes.", "link": "Drag a box to make it a link.",
    "redact": "Drag over content to mark it for redaction. Apply redactions to remove it for good.",
    "signature": "Drag a box (or click) where your signature goes.",
    "digital_sign": "Drag a box where the visible digital signature goes.",
    "field_text": "Drag a box for a new text field.", "field_checkbox": "Click or drag for a new checkbox.",
    "field_dropdown": "Drag a box for a new dropdown.", "measure": "Drag between two points to measure.",
}


class Cancelled(Exception):
    pass


def _asset(name: str) -> str | None:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    p = os.path.join(base, "assets", name)
    return p if os.path.exists(p) else None


def _unrot_rect(page: pymupdf.Page, rect: pymupdf.Rect) -> pymupdf.Rect:
    """Viewer coordinates (what you see) -> page coordinates the PDF uses (before rotation)."""
    r = pymupdf.Rect(rect) * page.derotation_matrix
    return r.normalize()


def _unrot_pt(page: pymupdf.Page, pt: pymupdf.Point) -> pymupdf.Point:
    return pymupdf.Point(pt) * page.derotation_matrix


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.theme = Theme()
        self.theme.apply(QApplication.instance(), self.settings.value("theme", "system"))
        self.doc: pymupdf.Document | None = None
        self.path: str | None = None
        self.dirty = False
        self.signed_file = False
        self.undo_stack: list[bytes] = []
        self.redo_stack: list[bytes] = []
        self.hits: list[tuple[int, pymupdf.Rect]] = []
        self.hit_index = -1
        self.setWindowTitle(APP_NAME)
        self.resize(1320, 860)
        self.setAcceptDrops(True)

        self.view = PageView(self)
        self.view.setBackgroundBrush(QColor(self.theme.c["canvas"]))
        self.view.setFrameShape(QFrame.NoFrame)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.view.regionSelected.connect(self.on_region)
        self.view.pointClicked.connect(self.on_point)
        self.view.strokeFinished.connect(self.on_stroke)
        self.view.lineMeasured.connect(self.on_measure)
        self.view.currentPageChanged.connect(self._on_page_changed)
        self.view.zoomChanged.connect(self._on_zoom)

        self._build_actions()
        self._build_menus()
        self._build_toolbars()
        self._build_docks()
        self._build_statusbar()
        self.welcome = self._build_welcome()
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.view)
        self._update_state()
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

    # ================================================================ actions
    def act(self, text, slot, shortcut=None, icon=None, tip=None, checkable=False):
        a = QAction(text, self)
        if isinstance(icon, str):
            self.theme.bind(a, icon)
        elif icon is not None:
            a.setIcon(icon)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if tip:
            a.setStatusTip(tip)
        a.setCheckable(checkable)
        a.triggered.connect(lambda checked=False: self._guard(slot))
        return a

    def _guard(self, slot):
        try:
            slot()
        except Cancelled:
            self.set_status("Cancelled.")
        except Exception as exc:  # noqa: BLE001  show every failure to the user instead of crashing
            traceback.print_exc()
            QMessageBox.warning(self, APP_NAME, str(exc) or exc.__class__.__name__)

    def tool_action(self, text, tool, shortcut=None):
        a = QAction(text, self)
        a.setCheckable(True)
        a.setData(tool)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.setStatusTip(TOOL_HINTS.get(tool, ""))
        a.setToolTip(f"{text}  ({a.shortcut().toString()})" if shortcut else text)
        self.theme.bind(a, TOOL_ICONS[tool])
        self.tool_group.addAction(a)
        self.tool_actions[tool] = a
        return a

    def _build_actions(self):
        A = self.act
        self.a_open = A("&Open…", self.open_dialog, QKeySequence.Open, "folder-open-outline")
        self.a_save = A("&Save", self.save, QKeySequence.Save, "content-save-outline")
        self.a_save_as = A("Save &As…", self.save_as, QKeySequence.SaveAs)
        self.a_close = A("&Close", self.close_doc, QKeySequence.Close, "close")
        self.a_print = A("&Print…", self.print_doc, QKeySequence.Print, "printer-outline")
        self.a_undo = A("&Undo", self.undo, QKeySequence.Undo, "undo")
        self.a_redo = A("&Redo", self.redo, QKeySequence.Redo, "redo")
        self.a_zoom_in = A("Zoom &In", lambda: self.view.set_zoom(self.view.zoom * 1.2), QKeySequence.ZoomIn, "plus")
        self.a_zoom_out = A("Zoom &Out", lambda: self.view.set_zoom(self.view.zoom / 1.2), QKeySequence.ZoomOut,
                            "minus")
        self.a_fit_w = A("Fit &Width", self.view.fit_width, "Ctrl+2", "arrow-expand-horizontal")
        self.a_fit_p = A("Fit &Page", self.view.fit_page, "Ctrl+0", "fit-to-page-outline")
        self.a_actual = A("&Actual Size", lambda: self.view.set_zoom(1.0), "Ctrl+1")
        self.a_find = A("&Find…", lambda: (self.search.setFocus(), self.search.selectAll()), QKeySequence.Find,
                        "magnify")
        self.a_find_prev = A("Previous match", lambda: self.find_next(-1), "Shift+F3", "chevron-up")
        self.a_find_next = A("Next match", self.find_next, "F3", "chevron-down")
        self.tool_group = QActionGroup(self)
        self.tool_group.setExclusive(True)
        self.tool_group.triggered.connect(lambda a: self.set_tool(a.data()))
        self.tool_actions: dict[str, QAction] = {}
        T = self.tool_action
        T("Hand", "hand", "H").setChecked(True)
        T("Select Text", "select_text", "V")
        T("Highlight", "highlight", "Ctrl+Shift+H")
        T("Underline", "underline")
        T("Strikeout", "strikeout")
        T("Sticky Note", "note", "Ctrl+Shift+N")
        T("Text Box", "textbox")
        T("Rectangle", "rect")
        T("Ellipse", "circle")
        T("Arrow", "arrow")
        T("Line", "line")
        T("Draw", "ink")
        T("Stamp", "stamp")
        T("Add Text", "add_text", "Ctrl+Shift+T")
        T("Edit Text", "edit_text", "Ctrl+E")
        T("Add Image", "add_image")
        T("Add Link", "link")
        T("Redact", "redact", "Ctrl+Shift+R")
        T("Sign", "signature", "Ctrl+Shift+S")
        T("Digital Signature", "digital_sign")
        T("Text Field", "field_text")
        T("Checkbox", "field_checkbox")
        T("Dropdown", "field_dropdown")
        T("Measure", "measure", "M")

    def _build_menus(self):
        mb = self.menuBar()
        A = self.act
        tools = self.tool_actions

        m = mb.addMenu("&File")
        m.addAction(self.a_open)
        self.recent_menu = m.addMenu("Open &Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        create_m = m.addMenu("&Create PDF")
        create_m.addAction(A("From Files (combine PDFs, images, Office, text)…", self.create_from_files, "Ctrl+N"))
        create_m.addAction(A("From Images…", self.create_from_images))
        create_m.addAction(A("From Web Page…", self.create_from_web))
        create_m.addAction(A("From Typed Text…", self.create_from_text))
        m.addSeparator()
        m.addAction(self.a_save)
        m.addAction(self.a_save_as)
        m.addAction(self.a_close)
        m.addSeparator()
        m.addAction(self.a_print)
        m.addAction(A("Document &Properties…", self.properties, "Ctrl+D"))
        m.addSeparator()
        m.addAction(A("E&xit", self.close, QKeySequence.Quit))

        m = mb.addMenu("&Edit")
        m.addAction(self.a_undo)
        m.addAction(self.a_redo)
        m.addSeparator()
        m.addAction(self.a_find)
        m.addAction(A("Find and &Replace Text…", self.replace_text, "Ctrl+H"))
        m.addSeparator()
        for t in ("select_text", "edit_text", "add_text", "add_image", "link"):
            m.addAction(tools[t])
        m.addSeparator()
        m.addAction(A("Header and Footer…", self.header_footer))
        m.addAction(A("Page Numbers…", self.page_numbers))
        m.addAction(A("Watermark (Text)…", self.watermark))
        m.addAction(A("Watermark (Image)…", self.image_watermark))
        m.addAction(A("Bates Numbering…", self.bates))
        m.addAction(A("Add Bookmark for This Page…", self.add_bookmark, "Ctrl+B"))

        m = mb.addMenu("&Pages")
        m.addAction(A("Rotate &Right", lambda: self.rotate(90), "Ctrl+]"))
        m.addAction(A("Rotate &Left", lambda: self.rotate(-90), "Ctrl+["))
        m.addAction(A("&Delete Pages…", self.delete_pages))
        m.addAction(A("E&xtract Pages…", self.extract_pages))
        m.addAction(A("Insert &Blank Page", self.insert_blank))
        m.addAction(A("&Insert Pages from File…", self.insert_from_file))
        m.addAction(A("&Crop Pages…", self.crop_pages))
        m.addAction(A("Resize to &Paper Size…", self.resize_pages))
        m.addSeparator()
        m.addAction(A("&Split Document…", self.split_doc))
        m.addAction(A("&Merge Files…", self.merge_files))
        m.addAction(A("Go to Page…", self.go_to_page_dialog, "Ctrl+G"))

        m = mb.addMenu("&Comment")
        for t in ("highlight", "underline", "strikeout", "note", "textbox", "rect", "circle", "arrow", "line",
                  "ink", "stamp"):
            m.addAction(tools[t])
        m.addSeparator()
        m.addAction(A("Highlight All Occurrences…", self.highlight_all))
        m.addAction(A("Export Comments…", self.export_comments))
        m.addAction(A("Flatten Comments", self.flatten_comments))

        m = mb.addMenu("Con&vert")
        m.addAction(A("To &Word (.docx)…", lambda: self.export("word")))
        m.addAction(A("To &Excel (.xlsx)…", lambda: self.export("excel")))
        m.addAction(A("To &PowerPoint (.pptx)…", lambda: self.export("pptx")))
        m.addAction(A("To &Images (PNG/JPG/TIFF)…", lambda: self.export("images")))
        m.addAction(A("To &Text (.txt)…", lambda: self.export("text")))
        m.addAction(A("To &HTML…", lambda: self.export("html")))

        m = mb.addMenu("&Forms")
        for t in ("field_text", "field_checkbox", "field_dropdown"):
            m.addAction(tools[t])
        m.addSeparator()
        m.addAction(A("&Detect Form Fields Automatically", self.detect_fields))
        m.addAction(A("Show Form &Fields Panel", lambda: self._show_side("Form")))
        m.addAction(A("&Flatten Form", self.flatten_form))

        m = mb.addMenu("&Sign")
        m.addAction(tools["signature"])
        m.addSeparator()
        m.addAction(A("Create My &Digital ID…", self.create_digital_id))
        m.addAction(tools["digital_sign"])
        m.addAction(A("Digitally Sign (Invisible)…", lambda: self.digital_sign(None, None)))
        m.addAction(A("&Verify Signatures", self.verify_signatures))

        m = mb.addMenu("P&rotect")
        m.addAction(A("&Password Protect…", self.encrypt))
        m.addAction(A("&Remove Password…", self.decrypt))
        m.addSeparator()
        m.addAction(tools["redact"])
        m.addAction(A("&Find and Redact…", self.find_redact))
        m.addAction(A("&Apply Redactions", self.apply_redactions))
        m.addSeparator()
        m.addAction(A("Remove &Hidden Information", self.remove_hidden))

        m = mb.addMenu("&Tools")
        m.addAction(A("&OCR: Make Scans Searchable…", self.run_ocr, "Ctrl+Shift+O"))
        m.addAction(A("&Compare Files…", self.compare_files))
        m.addAction(A("Com&press (Reduce File Size)…", self.compress))
        m.addAction(A("Save as PDF/&A (Archive)…", self.pdfa))
        m.addAction(A("Accessibility &Check…", self.accessibility))
        m.addAction(tools["measure"])

        m = mb.addMenu("&View")
        for a in (self.a_zoom_in, self.a_zoom_out, self.a_actual, self.a_fit_w, self.a_fit_p):
            m.addAction(a)
        m.addSeparator()
        tm = m.addMenu("&Theme")
        self.theme_group = QActionGroup(self)
        current = self.settings.value("theme", "system")
        for key, label in (("system", "Match Windows"), ("light", "Light"), ("dark", "Dark")):
            a = QAction(label, self, checkable=True)
            a.setChecked(key == current)
            a.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            self.theme_group.addAction(a)
            tm.addAction(a)
        m.addSeparator()
        self.view_menu = m

        m = mb.addMenu("&Help")
        m.addAction(A("&About Patra", self.about))

    def _build_toolbars(self):
        # ---- Header: app identity, file actions, search, theme and panel toggles
        hb = QToolBar("Header")
        hb.setObjectName("header")
        hb.setMovable(False)
        hb.setIconSize(QSize(20, 20))
        hb.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.addToolBar(Qt.TopToolBarArea, hb)
        logo = QLabel()
        logo_path = _asset("patra.png")
        if logo_path:
            logo.setPixmap(QPixmap(logo_path).scaled(26, 26, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        hb.addWidget(logo)
        title = QLabel(APP_NAME)
        title.setObjectName("appTitle")
        hb.addWidget(title)
        self.doc_title = QLabel("")
        self.doc_title.setObjectName("docTitle")
        hb.addWidget(self.doc_title)
        hb.addSeparator()
        open_btn = QToolButton()
        open_btn.setDefaultAction(self.a_open)
        open_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        open_btn.setText("Open")
        hb.addWidget(open_btn)
        for a in (self.a_save, self.a_print, self.a_undo, self.a_redo):
            a.setToolTip(f"{a.text().replace('&', '').rstrip('…')}  ({a.shortcut().toString()})")
            hb.addAction(a)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        hb.addWidget(spacer)
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Search in document   Ctrl+F")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(280)
        self.theme.bind(self.search.addAction(self.theme.icon("magnify"), QLineEdit.LeadingPosition), "magnify")
        self.search.returnPressed.connect(lambda: self._guard(self.find_next))
        self.search.textChanged.connect(self._search_changed)
        hb.addWidget(self.search)
        self.hit_label = QLabel("")
        self.hit_label.setObjectName("docTitle")
        hb.addWidget(self.hit_label)
        hb.addAction(self.a_find_prev)
        hb.addAction(self.a_find_next)
        hb.addSeparator()
        self.a_theme_toggle = self.act("Switch light/dark theme", self.toggle_theme, "Ctrl+Shift+L")
        self._set_theme_icon()
        hb.addAction(self.a_theme_toggle)
        self.a_toggle_pages = self.act("Show or hide pages", lambda: self.pages_dock.setVisible(
            not self.pages_dock.isVisible()), "F4", "dock-left")
        self.a_toggle_panel = self.act("Show or hide side panel", lambda: self.side_dock.setVisible(
            not self.side_dock.isVisible()), "F6", "dock-right")
        hb.addAction(self.a_toggle_pages)
        hb.addAction(self.a_toggle_panel)

        # ---- Tool rail: every tool as an icon, grouped
        rail = QToolBar("Tools")
        rail.setObjectName("rail")
        rail.setMovable(False)
        rail.setOrientation(Qt.Vertical)
        rail.setIconSize(QSize(21, 21))
        rail.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.addToolBar(Qt.LeftToolBarArea, rail)
        T = self.tool_actions

        def group_button(name, icon, tools):
            btn = QToolButton()
            btn.setCheckable(True)
            btn.setToolTip(name)
            btn.setPopupMode(QToolButton.InstantPopup)
            self.theme.bind(btn, icon)
            menu = QMenu(btn)
            for t in tools:
                menu.addAction(T[t])
            btn.setMenu(menu)
            rail.addWidget(btn)
            return btn

        groups = [("hand", "select_text"),
                  ("highlight", "underline", "strikeout", "note", "textbox", "ink", "SHAPES", "stamp"),
                  ("add_text", "edit_text", "add_image", "link"),
                  ("FIELDS",), ("redact",), ("signature", "digital_sign"), ("measure",)]
        for i, g in enumerate(groups):
            if i:
                rail.addSeparator()
            for t in g:
                if t == "SHAPES":
                    self.shapes_btn = group_button("Shapes: rectangle, ellipse, arrow, line", "shape-outline",
                                                   SHAPE_TOOLS)
                elif t == "FIELDS":
                    self.fields_btn = group_button("Form fields: text, checkbox, dropdown", "form-textbox",
                                                   FIELD_TOOLS)
                else:
                    rail.addAction(T[t])

    def _build_docks(self):
        # Page thumbnails (drag to reorder, right-click for page actions)
        self.thumbs = QListWidget()
        self.thumbs.setObjectName("thumbs")
        self.thumbs.setFrameShape(QFrame.NoFrame)
        self.thumbs.setViewMode(QListWidget.IconMode)
        self.thumbs.setFlow(QListWidget.TopToBottom)
        self.thumbs.setWrapping(False)
        self.thumbs.setIconSize(QSize(120, 150))
        self.thumbs.setGridSize(QSize(150, 185))
        self.thumbs.setSpacing(6)
        self.thumbs.setMovement(QListWidget.Snap)
        self.thumbs.setDragDropMode(QAbstractItemView.InternalMove)
        self.thumbs.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.thumbs.setResizeMode(QListWidget.Adjust)
        self.thumbs.itemClicked.connect(lambda it: self.view.go_to_page(self.thumbs.row(it)))
        self.thumbs.model().rowsMoved.connect(self._thumb_moved)
        self.thumbs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.thumbs.customContextMenuRequested.connect(self._thumb_menu)
        dock = QDockWidget("Pages", self)
        dock.setObjectName("pages_dock")
        dock.setWidget(self.thumbs)
        dock.setMinimumWidth(150)
        dock.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)
        self.view_menu.addAction(dock.toggleViewAction())
        self.pages_dock = dock
        self._thumb_timer = QTimer(self, interval=0, timeout=self._render_thumbs)

        # Side panel: bookmarks, comments, form fields, signatures
        self.side = QTabWidget()
        self.bookmarks = QTreeWidget()
        self.bookmarks.setHeaderHidden(True)
        self.bookmarks.itemClicked.connect(lambda it, _c: self.view.go_to_page(it.data(0, Qt.UserRole)))
        self.side.addTab(self.bookmarks, "Bookmarks")

        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.setContentsMargins(2, 2, 2, 2)
        self.comments = QTableWidget(0, 3)
        self.comments.setHorizontalHeaderLabels(["Page", "Type", "Comment"])
        self.comments.horizontalHeader().setStretchLastSection(True)
        self.comments.verticalHeader().hide()
        self.comments.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.comments.cellDoubleClicked.connect(self._comment_go)
        self.comments.itemChanged.connect(self._comment_edited)
        cl.addWidget(self.comments)
        row = QHBoxLayout()
        for text, slot in (("Delete", self._comment_delete), ("Export…", self.export_comments)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, s=slot: self._guard(s))
            row.addWidget(b)
        cl.addLayout(row)
        self.side.addTab(cw, "Comments")

        fw = QWidget()
        fl = QVBoxLayout(fw)
        fl.setContentsMargins(2, 2, 2, 2)
        self.fields = QTableWidget(0, 3)
        self.fields.setHorizontalHeaderLabels(["Field", "Type", "Value"])
        self.fields.horizontalHeader().setStretchLastSection(True)
        self.fields.verticalHeader().hide()
        self.fields.itemChanged.connect(self._field_edited)
        self.fields.cellDoubleClicked.connect(lambda r, c: c != 2 and self.view.go_to_page(
            self.fields.item(r, 0).data(Qt.UserRole)[0]))
        fl.addWidget(QLabel("Type in the Value column to fill the form."))
        fl.addWidget(self.fields)
        row = QHBoxLayout()
        for text, slot in (("Delete field", self._field_delete), ("Detect fields", self.detect_fields),
                           ("Flatten", self.flatten_form)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, s=slot: self._guard(s))
            row.addWidget(b)
        fl.addLayout(row)
        self.side.addTab(fw, "Form")

        self.sig_list = QListWidget()
        self.sig_list.setWordWrap(True)
        self.side.addTab(self.sig_list, "Signatures")

        sdock = QDockWidget("Details", self)
        sdock.setObjectName("side_dock")
        sdock.setWidget(self.side)
        sdock.setMinimumWidth(300)
        sdock.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable)
        self.side.setDocumentMode(True)
        self.side.setUsesScrollButtons(False)
        self.side.tabBar().setExpanding(False)
        self.addDockWidget(Qt.RightDockWidgetArea, sdock)
        self.view_menu.addAction(sdock.toggleViewAction())
        self.side_dock = sdock
        state = self.settings.value("window_state")
        if state is not None:
            self.restoreState(state)

    def _show_side(self, tab):
        self.side_dock.show()
        for i in range(self.side.count()):
            if self.side.tabText(i) == tab:
                self.side.setCurrentIndex(i)

    def _build_statusbar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.status = QLabel()
        sb.addWidget(self.status, 1)
        self.page_status = QLabel()  # kept for compatibility; page info lives in the pill
        pill = QWidget()
        pill.setObjectName("zoomPill")
        h = QHBoxLayout(pill)
        h.setContentsMargins(8, 2, 8, 2)
        h.setSpacing(2)

        def tb(action):
            b = QToolButton()
            b.setDefaultAction(action)
            b.setIconSize(QSize(16, 16))
            b.setAutoRaise(True)
            h.addWidget(b)
            return b

        h.addWidget(QLabel("Page"))
        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setButtonSymbols(QSpinBox.NoButtons)
        self.page_spin.setAlignment(Qt.AlignRight)
        self.page_spin.setFixedWidth(46)
        self.page_spin.editingFinished.connect(lambda: self.view.go_to_page(self.page_spin.value() - 1))
        h.addWidget(self.page_spin)
        self.page_total = QLabel(" / 0 ")
        h.addWidget(self.page_total)
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setFixedHeight(16)
        h.addWidget(line)
        tb(self.a_zoom_out)
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.addItems(["50%", "75%", "100%", "125%", "150%", "200%", "300%", "Fit width", "Fit page"])
        self.zoom_box.setCurrentText("100%")
        self.zoom_box.setFixedWidth(92)
        self.zoom_box.activated.connect(self._zoom_box_changed)
        self.zoom_box.lineEdit().returnPressed.connect(self._zoom_box_changed)
        h.addWidget(self.zoom_box)
        tb(self.a_zoom_in)
        tb(self.a_fit_w)
        tb(self.a_fit_p)
        self.zoom_pill = pill
        sb.addPermanentWidget(pill)

    def _build_welcome(self) -> QWidget:
        page = QWidget()
        page.setObjectName("welcome")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(40, 40, 40, 40)
        col = QWidget()
        col.setMaximumWidth(820)
        v = QVBoxLayout(col)
        v.setSpacing(14)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(col, 10)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(2)

        head = QHBoxLayout()
        logo = QLabel()
        if _asset("patra.png"):
            logo.setPixmap(QPixmap(_asset("patra.png")).scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        head.addWidget(logo)
        tcol = QVBoxLayout()
        t = QLabel(APP_NAME)
        t.setObjectName("welcomeTitle")
        sub = QLabel("Read, edit, sign and convert PDFs. Everything stays on this PC.")
        sub.setObjectName("welcomeSub")
        tcol.addWidget(t)
        tcol.addWidget(sub)
        head.addLayout(tcol)
        head.addStretch(1)
        v.addLayout(head)

        drop = QFrame()
        drop.setObjectName("dropZone")
        dl = QVBoxLayout(drop)
        dl.setContentsMargins(24, 26, 24, 26)
        dl.setSpacing(10)
        ic = QLabel()
        ic.setAlignment(Qt.AlignCenter)
        self._drop_icon = ic
        dl.addWidget(ic)
        msg = QLabel("Drop a PDF here, or several files to combine them")
        msg.setAlignment(Qt.AlignCenter)
        msg.setObjectName("welcomeSub")
        dl.addWidget(msg)
        btns = QHBoxLayout()
        btns.addStretch(1)
        ob = QPushButton("  Open a file")
        ob.setProperty("primary", True)
        self.theme.bind(ob, "folder-open-outline", "on_accent")
        ob.clicked.connect(lambda: self._guard(self.open_dialog))
        btns.addWidget(ob)
        cb = QPushButton("  Combine files")
        self.theme.bind(cb, "file-multiple-outline")
        cb.clicked.connect(lambda: self._guard(self.create_from_files))
        btns.addWidget(cb)
        btns.addStretch(1)
        dl.addLayout(btns)
        v.addWidget(drop)

        lab = QLabel("QUICK ACTIONS")
        lab.setObjectName("sectionLabel")
        v.addSpacing(6)
        v.addWidget(lab)
        grid = QGridLayout()
        grid.setSpacing(10)
        cards = [("image-multiple-outline", "Images to PDF", self.create_from_images),
                 ("web", "Web page to PDF", self.create_from_web),
                 ("file-document-edit-outline", "Text to PDF", self.create_from_text),
                 ("file-compare", "Compare two PDFs", self.compare_files),
                 ("certificate-outline", "Create my digital ID", self.create_digital_id),
                 ("file-plus-outline", "Merge files", self.merge_files)]
        for i, (icon, text, slot) in enumerate(cards):
            b = QPushButton("  " + text)
            b.setObjectName("card")
            b.setIconSize(QSize(22, 22))
            b.setCursor(Qt.PointingHandCursor)
            self.theme.bind(b, icon, "accent")
            b.clicked.connect(lambda _=False, s=slot: self._guard(s))
            grid.addWidget(b, i // 3, i % 3)
        v.addLayout(grid)

        self.recent_label = QLabel("RECENT")
        self.recent_label.setObjectName("sectionLabel")
        v.addSpacing(6)
        v.addWidget(self.recent_label)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(2)
        v.addLayout(self.recent_box)
        self._refresh_welcome()
        return page

    def _refresh_welcome(self):
        if not hasattr(self, "recent_box"):
            return
        self._drop_icon.setPixmap(self.theme.icon("tray-arrow-up", "accent").pixmap(40, 40))
        while self.recent_box.count():
            w = self.recent_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        recent = [p for p in (self.settings.value("recent") or []) if os.path.exists(p)][:6]
        self.recent_label.setVisible(bool(recent))
        for p in recent:
            b = QPushButton(f"  {os.path.basename(p)}      {os.path.dirname(p)}")
            b.setObjectName("recent")
            b.setIcon(self.theme.icon("file-pdf-box", "accent"))
            b.setIconSize(QSize(20, 20))
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(p)
            b.clicked.connect(lambda _=False, p=p: self._guard(lambda: self.open_file(p)))
            self.recent_box.addWidget(b)

    def set_theme(self, choice: str):
        self.settings.setValue("theme", choice)
        self.theme.apply(QApplication.instance(), choice)
        self.view.setBackgroundBrush(QColor(self.theme.c["canvas"]))
        self._set_theme_icon()
        self._refresh_welcome()
        for a in self.theme_group.actions():
            a.setChecked(a.text() == {"system": "Match Windows", "light": "Light", "dark": "Dark"}[choice])

    def toggle_theme(self):
        self.set_theme("light" if self.theme.mode == "dark" else "dark")

    def _set_theme_icon(self):
        self.a_theme_toggle.setIcon(self.theme.icon("weather-sunny" if self.theme.mode == "dark" else
                                                    "weather-night"))

    # ================================================================ document lifecycle
    def require_doc(self) -> pymupdf.Document:
        if not self.doc:
            raise RuntimeError("Open a PDF first (File > Open).")
        return self.doc

    def open_dialog(self):
        if not self.maybe_save():
            return
        start = os.path.dirname(self.path) if self.path else self.settings.value("last_dir", "")
        path, _ = QFileDialog.getOpenFileName(self, "Open", start, OPEN_FILTER)
        if path:
            self.open_file(path)

    def open_file(self, path: str):
        if not self.maybe_save():
            return
        ext = Path(path).suffix.lower()
        self.set_status(f"Opening {os.path.basename(path)}…")
        QApplication.processEvents()
        if ext == ".pdf":
            doc = pymupdf.open("pdf", Path(path).read_bytes())
            if doc.needs_pass:
                while True:
                    pw, ok = QInputDialog.getText(self, "Password", f"{os.path.basename(path)} is protected. "
                                                  "Enter its password:", QLineEdit.Password)
                    if not ok:
                        return
                    if doc.authenticate(pw):
                        break
                    QMessageBox.warning(self, APP_NAME, "That password is not correct.")
            self._set_doc(doc, path)
        else:
            doc = create.file_to_pdf_doc(path)
            self._set_doc(doc, None)
            self.dirty = True
            self.set_status(f"Converted {os.path.basename(path)} to PDF. Save it to keep it.")
        self._add_recent(path)
        self.settings.setValue("last_dir", os.path.dirname(path))
        self._update_state()

    def _set_doc(self, doc: pymupdf.Document, path: str | None):
        self.doc, self.path = doc, path
        self.dirty = False
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.hits, self.hit_index = [], -1
        self.signed_file = any(w.field_type == pymupdf.PDF_WIDGET_TYPE_SIGNATURE and w.is_signed
                               for p in doc for w in p.widgets()) if doc.is_pdf else False
        self.view.set_document(doc)
        QTimer.singleShot(0, self.view.fit_width)
        self._rebuild_thumbs()
        self._refresh_panels()
        self._update_state()
        self.set_status(f"{doc.page_count} pages." + (" This file is digitally signed: see the Signatures tab."
                                                      if self.signed_file else ""))
        if self.signed_file:
            QTimer.singleShot(300, lambda: self._guard(lambda: self.verify_signatures(show=False)))

    def close_doc(self):
        if self.maybe_save():
            self.doc, self.path = None, None
            self.dirty = False
            self.view.set_document(None)
            self.thumbs.clear()
            self._refresh_panels()
            self._update_state()

    def maybe_save(self) -> bool:
        if not self.doc or not self.dirty:
            return True
        r = QMessageBox.question(self, APP_NAME, "Save changes to this document?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def _confirm_redactions(self) -> None:
        n = security.pending_redactions(self.doc)
        if n and QMessageBox.question(
                self, APP_NAME, f"{n} areas are marked for redaction but not removed yet. Apply the redactions "
                "now so the content is permanently removed?") == QMessageBox.Yes:
            self.modify(lambda d: security.apply_redactions(d))

    def save(self) -> bool:
        if not self.doc:
            return False
        if not self.path:
            return self.save_as()
        if self.signed_file and QMessageBox.warning(
                self, APP_NAME, "This file is digitally signed. Saving over it will make the signature invalid. "
                "Save anyway? (Choose No, then File > Save As to keep the signed original.)",
                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return False
        return self._write(self.path)

    def save_as(self) -> bool:
        if not self.doc:
            return False
        start = self.path or os.path.join(self.settings.value("last_dir", ""), "document.pdf")
        path, _ = QFileDialog.getSaveFileName(self, "Save As", start, PDF_FILTER)
        if not path:
            return False
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        if self._write(path):
            self.path = path
            self._add_recent(path)
            self._update_state()
            return True
        return False

    def _write(self, path: str) -> bool:
        self._confirm_redactions()
        data = self.doc.tobytes(garbage=3, deflate=True, encryption=pymupdf.PDF_ENCRYPT_KEEP)
        tmp = path + ".patra-tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        self.dirty = False
        self.signed_file = False
        self._update_state()
        self.set_status(f"Saved {os.path.basename(path)}.")
        return True

    # ================================================================ change tracking
    def modify(self, fn, pages: list[int] | None = None, structural: bool = False):
        """Run fn(doc) as one undoable change, then redraw."""
        doc = self.require_doc()
        snapshot = doc.tobytes()
        result = fn(doc)
        self.undo_stack.append(snapshot)
        del self.undo_stack[:-MAX_UNDO]
        self.redo_stack.clear()
        self.dirty = True
        if structural:
            self.view.set_document(doc, keep_position=True)
            self._rebuild_thumbs()
        else:
            self.view.refresh_pages(pages)
            self._update_thumbs(pages)
        self._refresh_panels()
        self._update_state()
        return result

    def replace_doc(self, new_doc: pymupdf.Document):
        """Swap in a whole new document (OCR, resize) as an undoable change."""
        self.undo_stack.append(self.doc.tobytes())
        del self.undo_stack[:-MAX_UNDO]
        self.redo_stack.clear()
        self.doc = new_doc
        self.dirty = True
        self.view.set_document(new_doc, keep_position=True)
        self._rebuild_thumbs()
        self._refresh_panels()
        self._update_state()

    def _restore(self, data: bytes):
        self.doc = pymupdf.open("pdf", data)
        self.dirty = True
        self.view.set_document(self.doc, keep_position=True)
        self._rebuild_thumbs()
        self._refresh_panels()
        self._update_state()

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.doc.tobytes())
            self._restore(self.undo_stack.pop())
            self.set_status("Undone.")

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.doc.tobytes())
            self._restore(self.redo_stack.pop())
            self.set_status("Redone.")

    def run_long(self, title: str, fn, busy: bool = False):
        """Run fn(progress) with a progress window. progress(i, n) updates it and allows Cancel."""
        dlg = QProgressDialog(title, "Cancel", 0, 0 if busy else 100, self)
        dlg.setWindowTitle(APP_NAME)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)
        dlg.show()
        QApplication.processEvents()
        QApplication.setOverrideCursor(Qt.WaitCursor)

        def progress(i, n):
            dlg.setMaximum(max(1, n))
            dlg.setValue(i)
            dlg.setLabelText(f"{title} ({i + 1} of {n})")
            QApplication.processEvents()
            if dlg.wasCanceled():
                raise Cancelled()

        try:
            return fn(progress)
        finally:
            QApplication.restoreOverrideCursor()
            dlg.close()

    # ================================================================ view state
    def set_status(self, text: str):
        self.status.setText(text)

    def _update_state(self):
        has = self.doc is not None
        name = os.path.basename(self.path) if self.path else ("Untitled" if has else "")
        self.setWindowTitle(f"{'• ' if self.dirty else ''}{name} - {APP_NAME}" if has else APP_NAME)
        self.doc_title.setText(f"/  {name}{'  •' if self.dirty else ''}" if has else "")
        if has and self.stack.currentWidget() is not self.view:
            self.stack.setCurrentWidget(self.view)
            self.pages_dock.show()
            self.side_dock.show()
            self.resizeDocks([self.pages_dock, self.side_dock], [190, 340], Qt.Horizontal)
        elif not has:
            if self.stack.currentWidget() is not self.welcome:
                self._refresh_welcome()
                self.stack.setCurrentWidget(self.welcome)
            self.pages_dock.hide()
            self.side_dock.hide()
        for a in (self.a_find_prev, self.a_find_next, self.a_zoom_in, self.a_zoom_out, self.a_fit_w,
                  self.a_fit_p, self.a_undo if not self.undo_stack else None):
            if a is not None:
                a.setEnabled(has and a is not self.a_undo)
        self.search.setEnabled(has)
        self.zoom_pill.setVisible(has)
        n = self.doc.page_count if has else 0
        self.page_spin.setMaximum(max(1, n))
        self.page_total.setText(f" / {n} ")
        self.a_undo.setEnabled(bool(self.undo_stack))
        self.a_redo.setEnabled(bool(self.redo_stack))
        for a in (self.a_save, self.a_save_as, self.a_print, self.a_close):
            a.setEnabled(has)
        if not has:
            self.set_status("Open a PDF, or drop files onto the window.")

    def _on_page_changed(self, p):
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(p + 1)
        self.page_spin.blockSignals(False)
        if self.doc:
            if 0 <= p < self.thumbs.count():
                self.thumbs.blockSignals(True)
                self.thumbs.setCurrentRow(p)
                self.thumbs.blockSignals(False)

    def _on_zoom(self, z):
        self.zoom_box.setCurrentText(f"{round(z * 100)}%")
        self._on_page_changed(self.current_page())

    def _zoom_box_changed(self, *_):
        t = self.zoom_box.currentText().strip().lower()
        if t == "fit width":
            self.view.fit_width()
        elif t == "fit page":
            self.view.fit_page()
        else:
            try:
                self.view.set_zoom(float(t.rstrip("%")) / 100)
            except ValueError:
                pass

    def set_tool(self, tool: str):
        self.view.set_tool(tool)
        self.tool_actions[tool].setChecked(True)
        self.shapes_btn.setChecked(tool in SHAPE_TOOLS)
        self.fields_btn.setChecked(tool in FIELD_TOOLS)
        self.set_status(TOOL_HINTS.get(tool, ""))

    def current_page(self) -> int:
        return self.view.current_page()

    def selected_pages(self) -> list[int]:
        rows = sorted(self.thumbs.row(i) for i in self.thumbs.selectedItems())
        return rows or [self.current_page()]

    # ---------- thumbnails ----------
    def _rebuild_thumbs(self):
        self.thumbs.blockSignals(True)
        self.thumbs.clear()
        if self.doc:
            blank = QPixmap(90, 116)
            blank.fill(Qt.white)
            for i in range(self.doc.page_count):
                it = QListWidgetItem(QIcon(blank), str(i + 1))
                it.setTextAlignment(Qt.AlignHCenter)
                self.thumbs.addItem(it)
        self.thumbs.blockSignals(False)
        self._thumb_next = 0
        self._thumb_timer.start()

    def _thumb_pixmap(self, pno: int) -> QPixmap:
        page = self.doc[pno]
        zoom = 120 / max(page.rect.width, page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        return QPixmap.fromImage(img)

    def _render_thumbs(self):
        if not self.doc or self._thumb_next >= min(self.doc.page_count, self.thumbs.count()):
            self._thumb_timer.stop()
            return
        for _ in range(6):
            i = self._thumb_next
            if i >= min(self.doc.page_count, self.thumbs.count()):
                break
            self.thumbs.item(i).setIcon(QIcon(self._thumb_pixmap(i)))
            self._thumb_next += 1

    def _update_thumbs(self, pages):
        if not self.doc:
            return
        if pages is None:
            self._rebuild_thumbs()
            return
        for p in pages:
            if p < self.thumbs.count():
                self.thumbs.item(p).setIcon(QIcon(self._thumb_pixmap(p)))

    def _thumb_moved(self, _parent, start, end, _dest, row):
        dest = row if row < start else row - 1
        self._guard(lambda: self.modify(lambda d: organize.move_page(d, start, dest), structural=True))

    def _thumb_menu(self, pos):
        if not self.doc:
            return
        m = QMenu(self)
        A = self.act
        for a in (A("Rotate Right", lambda: self.rotate(90)), A("Rotate Left", lambda: self.rotate(-90)),
                  A("Delete", lambda: self._delete(self.selected_pages())),
                  A("Extract…", lambda: self._extract(self.selected_pages())),
                  A("Insert Blank Page After", self.insert_blank),
                  A("Insert Pages from File After…", self.insert_from_file)):
            m.addAction(a)
        m.exec(self.thumbs.mapToGlobal(pos))

    # ---------- side panels ----------
    def _refresh_panels(self):
        doc = self.doc
        self.bookmarks.clear()
        self.comments.blockSignals(True)
        self.comments.setRowCount(0)
        self.fields.blockSignals(True)
        self.fields.setRowCount(0)
        if doc:
            parents = {0: self.bookmarks.invisibleRootItem()}
            for lvl, title, page, *_ in doc.get_toc(simple=False):
                parent = parents.get(lvl - 1, self.bookmarks.invisibleRootItem())
                it = QTreeWidgetItem(parent, [title])
                it.setData(0, Qt.UserRole, max(0, page - 1))
                parents[lvl] = it
            self.bookmarks.expandToDepth(0)
            for c in annotate.list_comments(doc):
                r = self.comments.rowCount()
                self.comments.insertRow(r)
                a = QTableWidgetItem(str(c["page"] + 1))
                a.setData(Qt.UserRole, (c["page"], c["xref"]))
                a.setFlags(a.flags() & ~Qt.ItemIsEditable)
                b = QTableWidgetItem(c["type"])
                b.setFlags(b.flags() & ~Qt.ItemIsEditable)
                self.comments.setItem(r, 0, a)
                self.comments.setItem(r, 1, b)
                self.comments.setItem(r, 2, QTableWidgetItem(c["text"]))
            for f in forms.list_fields(doc):
                r = self.fields.rowCount()
                self.fields.insertRow(r)
                a = QTableWidgetItem(f["name"])
                a.setData(Qt.UserRole, (f["page"], f["xref"]))
                a.setFlags(a.flags() & ~Qt.ItemIsEditable)
                hint = f["type"] + (f" ({', '.join(f['options'])})" if f["options"] else "")
                b = QTableWidgetItem(hint)
                b.setFlags(b.flags() & ~Qt.ItemIsEditable)
                self.fields.setItem(r, 0, a)
                self.fields.setItem(r, 1, b)
                val = f["value"]
                if f["type"] in ("CheckBox", "RadioButton"):
                    val = "Yes" if val not in ("Off", False, "", None) else "No"
                self.fields.setItem(r, 2, QTableWidgetItem("" if val is None else str(val)))
        self.comments.resizeColumnsToContents()
        self.comments.horizontalHeader().setStretchLastSection(True)
        self.comments.blockSignals(False)
        self.fields.blockSignals(False)

    def _comment_go(self, row, _col):
        pno, _ = self.comments.item(row, 0).data(Qt.UserRole)
        self.view.go_to_page(pno)

    def _comment_edited(self, item):
        if item.column() != 2:
            return
        pno, xref = self.comments.item(item.row(), 0).data(Qt.UserRole)
        text = item.text()
        self._guard(lambda: self.modify(lambda d: annotate.set_comment_text(d, pno, xref, text), [pno]))

    def _comment_delete(self):
        rows = sorted({i.row() for i in self.comments.selectedItems()}, reverse=True)
        if not rows:
            raise RuntimeError("Select a comment in the list first.")
        targets = [self.comments.item(r, 0).data(Qt.UserRole) for r in rows]

        def do(d):
            for pno, xref in targets:
                annotate.delete_comment(d, pno, xref)

        self.modify(do, sorted({p for p, _ in targets}))

    def _field_edited(self, item):
        if item.column() != 2:
            return
        pno, xref = self.fields.item(item.row(), 0).data(Qt.UserRole)
        value = item.text()
        self._guard(lambda: self.modify(lambda d: forms.set_field(d, pno, xref, value), [pno]))

    def _field_delete(self):
        rows = sorted({i.row() for i in self.fields.selectedItems()}, reverse=True)
        if not rows:
            raise RuntimeError("Select a field in the list first.")
        targets = [self.fields.item(r, 0).data(Qt.UserRole) for r in rows]

        def do(d):
            for pno, xref in targets:
                forms.delete_field(d, pno, xref)

        self.modify(do, sorted({p for p, _ in targets}))

    # ================================================================ mouse tools
    def on_region(self, pno: int, rect: pymupdf.Rect):
        self._guard(lambda: self._region(pno, rect))

    def _region(self, pno: int, rect: pymupdf.Rect):
        tool = self.view.tool
        page = self.doc[pno]
        small = getattr(rect, "small", False)
        r = _unrot_rect(page, rect)
        if tool == "select_text":
            text = page.get_textbox(r).strip()
            QGuiApplication.clipboard().setText(text)
            self.set_status(f"Copied {len(text)} characters." if text else "No text there.")
        elif tool in ("highlight", "underline", "strikeout"):
            colors = {"highlight": "#ffeb3b", "underline": "#1e88e5", "strikeout": "#e53935"}
            done = self.modify(lambda d: annotate.text_markup(d[pno], r, tool, colors[tool]), [pno])
            if not done:
                self.set_status("No text under that area. Scanned page? Run Tools > OCR first.")
        elif tool == "textbox":
            v = ask(self, "Text box", [("text", "Comment", "multiline"), ("size", "Font size", "int", 11, (6, 72)),
                                       ("color", "Text color", "color", "#000000")])
            if v and v["text"].strip():
                box = r if not small else pymupdf.Rect(r.x0, r.y0, r.x0 + 200, r.y0 + 60)
                self.modify(lambda d: annotate.text_box(d[pno], box, v["text"], v["size"], v["color"]), [pno])
        elif tool in ("rect", "circle", "arrow", "line"):
            self.modify(lambda d: annotate.shape(d[pno], r, tool), [pno])
        elif tool == "stamp":
            v = ask(self, "Stamp", [("label", "Stamp", "choice", "Approved", list(annotate.STAMPS))])
            if v:
                box = r if not small else pymupdf.Rect(r.x0, r.y0, r.x0 + 180, r.y0 + 54)
                self.modify(lambda d: annotate.stamp(d[pno], box, v["label"]), [pno])
        elif tool == "add_text":
            v = ask(self, "Add text", [("text", "Text", "multiline"), ("size", "Font size", "int", 12, (4, 144)),
                                       ("font", "Font", "choice", "Helvetica", list(edit.FONTS)),
                                       ("color", "Color", "color", "#000000")])
            if v and v["text"].strip():
                lines = v["text"].count("\n") + 1
                width = max(pymupdf.get_text_length(t, fontname=edit.FONTS[v["font"]], fontsize=v["size"])
                            for t in v["text"].splitlines() or [""]) + 6
                box = pymupdf.Rect(r.x0, r.y0, r.x0 + width, r.y0 + lines * v["size"] * 1.35 + 4) if small else r
                self.modify(lambda d: edit.add_text(d[pno], box, v["text"], v["size"], v["font"], v["color"]), [pno])
        elif tool == "edit_text":
            current = edit.page_text_in(page, r)
            if not current:
                self.set_status("No text found in that box. Scanned page? Run OCR first.")
                return
            v = ask(self, "Edit text", [("text", "Text", "multiline", current)],
                    intro="Change the text below. Patra matches the original size and color and re-wraps the "
                          "text inside the box you drew. The original words are removed for good.")
            if v is not None and v["text"] != current:
                self.modify(lambda d: edit.edit_text_in_box(d[pno], r, v["text"]), [pno])
        elif tool == "add_image":
            path, _ = QFileDialog.getOpenFileName(self, "Choose image", "", "Images (*.png *.jpg *.jpeg *.bmp *.gif)")
            if path:
                box = r if not small else pymupdf.Rect(r.x0, r.y0, r.x0 + 200, r.y0 + 150)
                self.modify(lambda d: edit.add_image(d[pno], box, path), [pno])
        elif tool == "link":
            v = ask(self, "Add link", [("target", "Web address or page number", "text", "", "https://… or 5")])
            if v and v["target"].strip():
                self.modify(lambda d: edit.add_link(d[pno], r, v["target"].strip()), [pno])
                self.set_status("Link added.")
        elif tool == "redact":
            self.modify(lambda d: security.mark_area(d[pno], r), [pno])
            self.set_status("Marked for redaction. Use Protect > Apply Redactions to remove it permanently.")
        elif tool == "signature":
            png = self._get_signature()
            if png:
                box = r if not small else pymupdf.Rect(r.x0, r.y0, r.x0 + 180, r.y0 + 60)
                self.modify(lambda d: sign.place_signature_image(d[pno], box, png), [pno])
        elif tool in ("field_text", "field_checkbox", "field_dropdown"):
            kind = {"field_text": "Text", "field_checkbox": "Checkbox", "field_dropdown": "Dropdown"}[tool]
            specs = [("name", "Field name", "text", forms.unique_name(self.doc, kind))]
            if kind == "Dropdown":
                specs.append(("options", "Choices (comma-separated)", "text", "Option 1, Option 2"))
            v = ask(self, f"New {kind.lower()} field", specs)
            if v:
                if kind == "Checkbox" and (small or r.width > 40):
                    box = pymupdf.Rect(r.x0, r.y0, r.x0 + 14, r.y0 + 14)
                elif small:
                    box = pymupdf.Rect(r.x0, r.y0, r.x0 + 180, r.y0 + 20)
                else:
                    box = r
                opts = [o.strip() for o in v.get("options", "").split(",") if o.strip()]
                self.modify(lambda d: forms.add_field(d[pno], box, kind, v["name"], opts), [pno])
                self._show_side("Form")
        elif tool == "digital_sign":
            self.digital_sign(pno, tuple(r))

    def on_point(self, pno: int, pt: pymupdf.Point):
        def go():
            if self.view.tool == "note":
                v = ask(self, "Sticky note", [("text", "Note", "multiline")])
                if v and v["text"].strip():
                    p = _unrot_pt(self.doc[pno], pt)
                    self.modify(lambda d: annotate.sticky_note(d[pno], p, v["text"]), [pno])
        self._guard(go)

    def on_stroke(self, pno: int, pts):
        page = self.doc[pno]
        stroke = [tuple(_unrot_pt(page, pymupdf.Point(x, y))) for x, y in pts]
        self._guard(lambda: self.modify(lambda d: annotate.freehand(d[pno], [stroke]), [pno]))

    def on_measure(self, pno: int, a: pymupdf.Point, b: pymupdf.Point):
        pts = abs(b - a)
        inches = pts / 72
        text = f"{inches:.2f} in  ({inches * 2.54:.2f} cm)"
        self.view.add_label(pno, b, text)
        self.set_status(f"Distance: {text}. Measurements are at the PDF's own scale (100%).")

    def _get_signature(self) -> bytes | None:
        saved = self.settings.value("signature_png")
        saved = bytes(saved) if saved else None
        dlg = SignatureDialog(self, saved)
        if dlg.exec() and dlg.png:
            if dlg.remember.isChecked():
                self.settings.setValue("signature_png", dlg.png)
            return dlg.png
        return None

    # ================================================================ search
    def _search_changed(self, text):
        self.hits, self.hit_index = [], -1
        self.hit_label.setText("")
        self.view.clear_overlays()

    def find_next(self, step: int = 1):
        doc = self.require_doc()
        term = self.search.text().strip()
        if not term:
            return
        if not self.hits:
            self.hits = [(p.number, pymupdf.Rect(r) * p.rotation_matrix) for p in doc for r in p.search_for(term)]
            self.hits = [(pno, r.normalize()) for pno, r in self.hits]
            self.hit_index = -1 if step > 0 else 0
        if not self.hits:
            self.hit_label.setText(" No matches ")
            return
        self.hit_index = (self.hit_index + step) % len(self.hits)
        self.view.show_hits(self.hits, self.hit_index)
        self.hit_label.setText(f" {self.hit_index + 1} of {len(self.hits)} ")

    # ================================================================ create
    def create_from_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose files to combine (in order)", "", OPEN_FILTER)
        if paths and self.maybe_save():
            out = pymupdf.open()
            toc = []

            def work(progress):
                for i, p in enumerate(paths):
                    progress(i, len(paths))
                    toc.append([1, Path(p).stem, out.page_count + 1])
                    out.insert_pdf(create.file_to_pdf_doc(p))

            self.run_long("Combining files", work)
            out.set_toc(toc)
            self._set_doc(pymupdf.open("pdf", out.tobytes()), None)
            self.dirty = True
            self._update_state()
            self.set_status(f"Combined {len(paths)} files into {out.page_count} pages. Save to keep it.")

    def create_from_images(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose images", "",
                                                "Images (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)")
        if paths and self.maybe_save():
            out = pymupdf.open()
            for p in paths:
                out.insert_pdf(create.image_to_pdf_doc(p))
            self._set_doc(pymupdf.open("pdf", out.tobytes()), None)
            self.dirty = True
            self._update_state()

    def create_from_web(self):
        v = ask(self, "PDF from web page", [("url", "Web address or HTML file", "text", "", "https://…")],
                intro="Links stay clickable. Pages that build their content with scripts may come out incomplete.")
        if v and v["url"].strip() and self.maybe_save():
            with tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, "web.pdf")
                self.run_long("Downloading page", lambda p: create.html_to_pdf(v["url"].strip(), out), busy=True)
                self._set_doc(pymupdf.open("pdf", Path(out).read_bytes()), None)
            self.dirty = True
            self._update_state()

    def create_from_text(self):
        v = ask(self, "PDF from text", [("text", "Text", "multiline"), ("size", "Font size", "int", 11, (6, 48))])
        if v and v["text"].strip() and self.maybe_save():
            with tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, "t.pdf")
                create.text_to_pdf(v["text"], out, v["size"])
                self._set_doc(pymupdf.open("pdf", Path(out).read_bytes()), None)
            self.dirty = True
            self._update_state()

    # ================================================================ edit
    def replace_text(self):
        self.require_doc()
        v = ask(self, "Find and replace text", [("old", "Find", "text"), ("new", "Replace with", "text"),
                                                ("case", "", "bool", True, "Match case")],
                intro="Replaces the words in the page itself, keeping their size and color. Works on text PDFs "
                      "(run OCR first on scans).")
        if v and v["old"]:
            n = self.modify(lambda d: edit.replace_text(d, v["old"], v["new"], match_case=v["case"]))
            self.set_status(f"Replaced {n} occurrences.")

    def _page_scope(self) -> tuple:
        return ("scope", "Pages", "text", "", "All pages (or e.g. 1-3, 7)")

    def _pages_from(self, spec: str) -> list[int] | None:
        return organize.parse_ranges(spec, self.doc.page_count) if spec.strip() else None

    def header_footer(self):
        self.require_doc()
        v = ask(self, "Header and footer", [("h", "Header", "text"), ("f", "Footer", "text", "Page {page} of {pages}"),
                                            ("size", "Font size", "int", 10, (5, 48)),
                                            ("color", "Color", "color", "#333333"), self._page_scope()],
                intro="Use {page}, {pages} and {date} to insert the page number, page count and today's date.")
        if v and (v["h"] or v["f"]):
            pages = self._pages_from(v["scope"])
            self.modify(lambda d: edit.header_footer(d, v["h"], v["f"], v["size"], v["color"], pages))

    def page_numbers(self):
        self.require_doc()
        pos = ["bottom-center", "bottom-right", "bottom-left", "top-center", "top-right", "top-left"]
        v = ask(self, "Page numbers", [("fmt", "Format", "text", "Page {page} of {pages}"),
                                       ("pos", "Position", "choice", "bottom-center", pos),
                                       ("start", "Start at", "int", 1, (0, 100000)),
                                       ("size", "Font size", "int", 10, (5, 48)), self._page_scope()])
        if v:
            pages = self._pages_from(v["scope"])
            self.modify(lambda d: edit.page_numbers(d, v["fmt"], v["pos"], v["start"], v["size"], pages=pages))

    def watermark(self):
        self.require_doc()
        v = ask(self, "Text watermark", [("text", "Text", "text", "CONFIDENTIAL"),
                                         ("size", "Font size", "int", 60, (8, 300)),
                                         ("color", "Color", "color", "#888888"),
                                         ("opacity", "Opacity (0-1)", "float", 0.25, (0.05, 1)),
                                         ("angle", "Angle", "int", 45, (-180, 180)), self._page_scope()])
        if v and v["text"]:
            pages = self._pages_from(v["scope"])
            self.modify(lambda d: edit.watermark(d, v["text"], v["size"], v["color"], v["opacity"], v["angle"],
                                                 pages))

    def image_watermark(self):
        self.require_doc()
        v = ask(self, "Image watermark", [("img", "Image", "file", "", "Images (*.png *.jpg *.jpeg)"),
                                          ("scale", "Size (share of page)", "float", 0.5, (0.05, 1))],
                intro="The image is placed behind the page content. A pale PNG works best.")
        if v and v["img"]:
            self.modify(lambda d: edit.image_watermark(d, v["img"], v["scale"]))

    def bates(self):
        self.require_doc()
        pos = ["bottom-right", "bottom-left", "bottom-center", "top-right", "top-left", "top-center"]
        v = ask(self, "Bates numbering", [("prefix", "Prefix", "text", ""), ("start", "Start number", "int", 1,
                                                                             (0, 10 ** 8)),
                                          ("digits", "Digits", "int", 6, (1, 12)), ("suffix", "Suffix", "text", ""),
                                          ("pos", "Position", "choice", "bottom-right", pos)])
        if v:
            last = self.modify(lambda d: edit.bates_number(d, v["prefix"], v["start"], v["digits"], v["suffix"],
                                                           v["pos"]))
            self.set_status(f"Bates numbers applied, ending at {last}.")

    def add_bookmark(self):
        self.require_doc()
        p = self.current_page()
        v = ask(self, "Add bookmark", [("title", "Title", "text", f"Page {p + 1}"),
                                       ("page", "Page", "int", p + 1, (1, self.doc.page_count)),
                                       ("level", "Level", "int", 1, (1, 6))])
        if v and v["title"]:
            self.modify(lambda d: edit.add_bookmark(d, v["title"], v["page"] - 1, v["level"]), [])
            self._show_side("Bookmarks")

    def properties(self):
        doc = self.require_doc()
        m = doc.metadata or {}
        size = len(doc.tobytes()) / 1024
        info = (f"Pages: {doc.page_count}   Size: about {size:,.0f} KB   PDF version: {m.get('format', '')}<br>"
                f"Created by: {m.get('creator', '')} / {m.get('producer', '')}<br>"
                f"Encrypted: {'yes' if doc.is_encrypted or m.get('encryption') else 'no'}   "
                f"PDF/A: {standards.pdfa_claim(doc) or 'no'}   Form fields: {len(forms.list_fields(doc))}")
        v = ask(self, "Document properties", [("info", "", "info", info), ("title", "Title", "text", m.get("title")),
                                              ("author", "Author", "text", m.get("author")),
                                              ("subject", "Subject", "text", m.get("subject")),
                                              ("keywords", "Keywords", "text", m.get("keywords"))])
        if v:
            self.modify(lambda d: edit.set_properties(d, v["title"], v["author"], v["subject"], v["keywords"]), [])

    # ================================================================ pages
    def rotate(self, deg):
        self.require_doc()
        pages = self.selected_pages()
        self.modify(lambda d: organize.rotate(d, pages, deg), structural=True)

    def delete_pages(self):
        self.require_doc()
        sel = self.selected_pages()
        v = ask(self, "Delete pages", [("pages", "Pages", "text", ", ".join(str(p + 1) for p in sel))])
        if v:
            self._delete(organize.parse_ranges(v["pages"], self.doc.page_count))

    def _delete(self, pages):
        if QMessageBox.question(self, APP_NAME, f"Delete {len(pages)} page(s)?") == QMessageBox.Yes:
            self.modify(lambda d: organize.delete_pages(d, pages), structural=True)

    def extract_pages(self):
        self.require_doc()
        v = ask(self, "Extract pages", [("pages", "Pages", "text", str(self.current_page() + 1), "e.g. 1-3, 8"),
                                        ("delete", "", "bool", False, "Delete them from this document")])
        if v:
            pages = organize.parse_ranges(v["pages"], self.doc.page_count)
            self._extract(pages, v["delete"])

    def _extract(self, pages, delete=False):
        path, _ = QFileDialog.getSaveFileName(self, "Save extracted pages", "extracted.pdf", PDF_FILTER)
        if path:
            organize.extract(self.doc, pages).save(path, garbage=3, deflate=True)
            if delete:
                self.modify(lambda d: organize.delete_pages(d, pages), structural=True)
            self.set_status(f"Saved {len(pages)} pages to {os.path.basename(path)}.")

    def insert_blank(self):
        self.require_doc()
        at = self.selected_pages()[-1] + 1
        self.modify(lambda d: organize.insert_blank(d, at, at - 1), structural=True)
        self.view.go_to_page(at)

    def insert_from_file(self):
        self.require_doc()
        path, _ = QFileDialog.getOpenFileName(self, "Insert pages from", "", OPEN_FILTER)
        if path:
            other = create.file_to_pdf_doc(path)
            v = ask(self, "Insert pages", [("after", "Insert after page", "int", self.current_page() + 1,
                                            (0, self.doc.page_count))], intro="0 = at the very beginning.")
            if v:
                self.modify(lambda d: organize.insert_file(d, other, v["after"]), structural=True)

    def crop_pages(self):
        self.require_doc()
        v = ask(self, "Crop pages", [("l", "Left (inches)", "float", 0.5, (0, 20)),
                                     ("t", "Top (inches)", "float", 0.5, (0, 20)),
                                     ("r", "Right (inches)", "float", 0.5, (0, 20)),
                                     ("b", "Bottom (inches)", "float", 0.5, (0, 20)), self._page_scope()],
                intro="Trims the margins you enter from each page.")
        if v:
            pages = self._pages_from(v["scope"]) or list(range(self.doc.page_count))
            self.modify(lambda d: organize.crop(d, pages, v["l"] * 72, v["t"] * 72, v["r"] * 72, v["b"] * 72),
                        structural=True)

    def resize_pages(self):
        self.require_doc()
        v = ask(self, "Resize pages", [("paper", "Paper size", "choice", "letter",
                                        ["letter", "legal", "a4", "a3", "a5", "tabloid"])])
        if v:
            self.replace_doc(organize.resize_to(self.doc, v["paper"]))

    def split_doc(self):
        doc = self.require_doc()
        v = ask(self, "Split document", [("mode", "Split", "choice", "Every N pages",
                                          ["Every N pages", "By page ranges", "At each top-level bookmark"]),
                                         ("n", "N", "int", 1, (1, 10000)),
                                         ("ranges", "Ranges (one file each)", "text", "", "e.g. 1-3; 4-10; 11-"),
                                         ("dir", "Save into folder", "dir", self.settings.value("last_dir", ""))])
        if not v or not v["dir"]:
            return
        stem = Path(self.path).stem if self.path else "document"
        if v["mode"] == "Every N pages":
            outs = organize.split_every(doc, v["n"], v["dir"], stem)
        elif v["mode"] == "By page ranges":
            outs = organize.split_by_ranges(doc, [s for s in v["ranges"].split(";") if s.strip()], v["dir"], stem)
        else:
            tops = [t[2] for t in doc.get_toc() if t[0] == 1]
            if not tops:
                raise RuntimeError("This document has no bookmarks to split at.")
            bounds = tops + [doc.page_count + 1]
            specs = [f"{a}-{b - 1}" for a, b in zip(bounds, bounds[1:]) if b - 1 >= a]
            outs = organize.split_by_ranges(doc, specs, v["dir"], stem)
        QMessageBox.information(self, APP_NAME, f"Created {len(outs)} files in {v['dir']}.")

    def merge_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose files to merge (in order)", "", OPEN_FILTER)
        if not paths:
            return
        if self.doc and QMessageBox.question(self, APP_NAME, "Add these files to the end of the open document? "
                                             "(No = make a new document from them)") == QMessageBox.Yes:
            def do(d):
                for p in paths:
                    start = d.page_count
                    d.insert_pdf(create.file_to_pdf_doc(p))
                    edit.add_bookmark(d, Path(p).stem, start)
            self.modify(do, structural=True)
        else:
            self._open_paths_as_new(paths)

    def _open_paths_as_new(self, paths):
        if not self.maybe_save():
            return
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "merged.pdf")
            self.run_long("Merging", lambda p: create.combine_files(paths, out), busy=True)
            self._set_doc(pymupdf.open("pdf", Path(out).read_bytes()), None)
        self.dirty = True
        self._update_state()

    def go_to_page_dialog(self):
        doc = self.require_doc()
        n, ok = QInputDialog.getInt(self, "Go to page", "Page:", self.current_page() + 1, 1, doc.page_count)
        if ok:
            self.view.go_to_page(n - 1)

    # ================================================================ comments
    def highlight_all(self):
        self.require_doc()
        v = ask(self, "Highlight all", [("term", "Word or phrase", "text", self.search.text()),
                                        ("color", "Color", "color", "#ffeb3b")])
        if v and v["term"]:
            n = self.modify(lambda d: annotate.highlight_search(d, v["term"], v["color"]))
            self.set_status(f"Highlighted {n} occurrences.")

    def export_comments(self):
        self.require_doc()
        path, _ = QFileDialog.getSaveFileName(self, "Export comments", "comments.docx",
                                              "Word (*.docx);;Text (*.txt)")
        if path:
            n = annotate.export_comments(self.doc, path)
            self.set_status(f"Exported {n} comments.")

    def flatten_comments(self):
        self.require_doc()
        if QMessageBox.question(self, APP_NAME, "Make all comments a permanent part of the pages? They will no "
                                "longer be editable.") == QMessageBox.Yes:
            self.modify(annotate.flatten_comments)

    # ================================================================ convert
    def export(self, kind: str):
        doc = self.require_doc()
        stem = Path(self.path).stem if self.path else "document"
        start_dir = os.path.dirname(self.path) if self.path else self.settings.value("last_dir", "")
        ext = {"word": "docx", "excel": "xlsx", "pptx": "pptx", "text": "txt", "html": "html"}.get(kind)
        if kind == "images":
            v = ask(self, "Export as images", [("fmt", "Format", "choice", "png", ["png", "jpg", "tiff"]),
                                               ("dpi", "Resolution (dpi)", "int", 150, (36, 600)),
                                               ("dir", "Folder", "dir", start_dir), self._page_scope()])
            if v and v["dir"]:
                pages = self._pages_from(v["scope"])
                outs = self.run_long("Exporting images", lambda p: convert.to_images(
                    doc, v["dir"], stem, v["fmt"], v["dpi"], pages, p))
                self.set_status(f"Saved {len(outs)} images to {v['dir']}.")
            return
        out, _ = QFileDialog.getSaveFileName(self, "Export", os.path.join(start_dir, f"{stem}.{ext}"),
                                             f"*.{ext}")
        if not out:
            return
        if kind == "word":
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "src.pdf")
                doc.save(src)
                self.run_long("Converting to Word (this can take a while)",
                              lambda p: convert.to_word(src, out), busy=True)
        elif kind == "excel":
            n = self.run_long("Finding tables", lambda p: convert.to_excel(doc, out, p))
            self.set_status(f"Saved {n} tables to Excel.")
        elif kind == "pptx":
            self.run_long("Making slides", lambda p: convert.to_powerpoint(doc, out, progress=p))
        elif kind == "text":
            convert.to_text(doc, out)
        else:
            convert.to_html(doc, out)
        if QMessageBox.question(self, APP_NAME, f"Saved {os.path.basename(out)}. Open it now?") == QMessageBox.Yes:
            _open_externally(out)

    # ================================================================ forms
    def detect_fields(self):
        self.require_doc()
        n = self.modify(forms.detect_fields)
        self._show_side("Form")
        self.set_status(f"Added {n} fields. Check them, then fill in the Form panel or on the page."
                        if n else "No blank lines or boxes found to turn into fields.")

    def flatten_form(self):
        self.require_doc()
        if QMessageBox.question(self, APP_NAME, "Lock the form so its current values become part of the page? "
                                "It can't be filled in again afterwards.") == QMessageBox.Yes:
            self.modify(forms.flatten)

    # ================================================================ sign
    def create_digital_id(self):
        v = ask(self, "Create my digital ID", [
            ("name", "Your name", "text"), ("email", "Email", "text"), ("org", "Organization (optional)", "text"),
            ("pw", "Password", "password"), ("pw2", "Repeat password", "password"),
            ("out", "Save as", "savefile", os.path.join(os.path.expanduser("~"), "MyDigitalID.pfx"),
             "Digital ID (*.pfx)")],
            intro="A digital ID lets you sign PDFs so anyone can check the file wasn't changed after you signed. "
                  "A self-made ID shows as 'identity not verified' to others unless they trust it. For signatures "
                  "trusted automatically everywhere, buy an ID from an Adobe Approved Trust List provider and use "
                  "that .pfx file instead.")
        if not v:
            return
        if not v["name"].strip() or not v["out"]:
            raise RuntimeError("Enter your name and where to save the ID.")
        if v["pw"] != v["pw2"]:
            raise RuntimeError("The passwords don't match.")
        sign.create_digital_id(v["name"].strip(), v["email"].strip(), v["org"].strip(), v["pw"], v["out"])
        self.settings.setValue("pfx_path", v["out"])
        QMessageBox.information(self, APP_NAME, f"Digital ID saved to {v['out']}. Keep it and its password safe.")

    def digital_sign(self, pno, rect):
        doc = self.require_doc()
        if security.pending_redactions(doc):
            self._confirm_redactions()
        v = ask(self, "Digitally sign", [
            ("pfx", "Digital ID (.pfx/.p12)", "file", self.settings.value("pfx_path", ""),
             "Digital ID (*.pfx *.p12)"),
            ("pw", "Password", "password"), ("reason", "Reason", "text", "I approve this document"),
            ("location", "Location", "text", ""),
            ("out", "Save signed file as", "savefile",
             (os.path.splitext(self.path)[0] + "_signed.pdf") if self.path else "signed.pdf", PDF_FILTER)],
            intro="Signing saves a new, signed copy. Any change after signing makes the signature invalid, so "
                  "finish all edits first.")
        if not v or not v["pfx"] or not v["out"]:
            return
        name = sign.digital_sign(doc.tobytes(garbage=1), v["pfx"], v["pw"], v["out"], page=pno or 0, rect=rect,
                                 reason=v["reason"], location=v["location"])
        self.settings.setValue("pfx_path", v["pfx"])
        self.dirty = False
        self.open_file(v["out"])
        self.set_tool("hand")
        self.set_status(f"Signed and saved as {os.path.basename(v['out'])} ({name}).")

    def verify_signatures(self, show: bool = True):
        self.require_doc()
        if self.path and not self.dirty:
            src, tmp = self.path, None
        else:
            tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
            tmp.write(self.doc.tobytes())
            tmp.close()
            src = tmp.name
        try:
            res = sign.verify_signatures(src)
        finally:
            if tmp:
                os.unlink(tmp.name)
        self.sig_list.clear()
        if not res:
            self.sig_list.addItem("This document has no digital signatures.")
        for r in res:
            mark = "✔" if r.intact and r.valid else "✖"
            it = QListWidgetItem(f"{mark} {r.field}: signed by {r.signer}\n{r.signed_at}\n{r.summary}")
            it.setForeground(Qt.darkGreen if r.intact and r.valid else Qt.red)
            self.sig_list.addItem(it)
        self._show_side("Signatures")

    # ================================================================ protect
    def encrypt(self):
        self.require_doc()
        v = ask(self, "Password protect", [
            ("open", "Password to open", "password"), ("open2", "Repeat", "password"),
            ("owner", "Permissions password (optional)", "password"),
            ("print", "", "bool", True, "Allow printing"), ("copy", "", "bool", True, "Allow copying text"),
            ("edit", "", "bool", True, "Allow editing"), ("comments", "", "bool", True, "Allow comments"),
            ("formsok", "", "bool", True, "Allow filling forms"),
            ("out", "Save protected copy as", "savefile",
             (os.path.splitext(self.path)[0] + "_protected.pdf") if self.path else "protected.pdf", PDF_FILTER)],
            intro="Uses AES-256 encryption. If you forget the open password, the file can't be recovered.")
        if not v:
            return
        if v["open"] != v["open2"]:
            raise RuntimeError("The passwords don't match.")
        if not v["out"]:
            return
        self._confirm_redactions()
        security.encrypt(self.doc, v["out"], v["open"], v["owner"], v["print"], v["copy"], v["edit"],
                         v["comments"], v["formsok"])
        QMessageBox.information(self, APP_NAME, f"Saved protected copy: {v['out']}")

    def decrypt(self):
        doc = self.require_doc()
        if not doc.is_encrypted and not (doc.metadata or {}).get("encryption"):
            QMessageBox.information(self, APP_NAME, "This document has no password.")
            return
        out, _ = QFileDialog.getSaveFileName(self, "Save unprotected copy",
                                             (os.path.splitext(self.path)[0] + "_unlocked.pdf") if self.path else "",
                                             PDF_FILTER)
        if out:
            security.decrypt_to(doc, out)
            self.set_status(f"Saved {os.path.basename(out)} without a password.")

    def find_redact(self):
        self.require_doc()
        presets = ["(none)"] + list(security.PRESET_PATTERNS)
        v = ask(self, "Find and redact", [("terms", "Words or phrases (one per line)", "multiline"),
                                          ("preset", "Also find", "choice", "(none)", presets),
                                          ("regex", "Custom pattern (regular expression)", "text")],
                intro="Matches are marked first so you can check them. Then use Apply Redactions to remove them.")
        if not v:
            return
        terms = [t.strip() for t in v["terms"].splitlines() if t.strip()]
        patterns = [p for p in (security.PRESET_PATTERNS.get(v["preset"]), v["regex"].strip()) if p]
        pattern = "|".join(f"(?:{p})" for p in patterns) or None
        n = self.modify(lambda d: security.mark_matches(d, terms, pattern))
        self.set_status(f"Marked {n} matches for redaction. Review them, then Protect > Apply Redactions.")

    def apply_redactions(self):
        doc = self.require_doc()
        n = security.pending_redactions(doc)
        if not n:
            QMessageBox.information(self, APP_NAME, "Nothing is marked for redaction. Use the Redact tool or "
                                    "Find and Redact first.")
            return
        if QMessageBox.question(self, APP_NAME, f"Permanently remove the content under {n} redaction marks? "
                                "This can be undone only until you close the document.") == QMessageBox.Yes:
            self.modify(security.apply_redactions)

    def remove_hidden(self):
        self.require_doc()
        if QMessageBox.question(self, APP_NAME, "Remove metadata, attached files, scripts, hidden text and other "
                                "hidden information?") == QMessageBox.Yes:
            self.modify(security.remove_hidden_info)

    # ================================================================ tools
    def run_ocr(self):
        doc = self.require_doc()
        langs = ocr.available_languages()
        if not langs:
            raise RuntimeError("OCR language files weren't found. Reinstall Patra.")
        scanned = sum(ocr.page_needs_ocr(p) for p in doc)
        default = "eng" if "eng" in langs else langs[0]
        names = [f"{l} - {ocr.LANGUAGE_NAMES.get(l, l)}" for l in langs]
        v = ask(self, "OCR: make scans searchable", [
            ("lang", "Language", "choice", f"{default} - {ocr.LANGUAGE_NAMES.get(default, default)}", names),
            ("lang2", "Second language (optional)", "choice", "(none)", ["(none)"] + names),
            ("dpi", "Quality (dpi)", "choice", "300", ["200", "300", "400"]),
            ("only", "", "bool", True, "Only pages that are scans (skip pages that already have text)")],
            intro=f"{scanned} of {doc.page_count} pages look like scans. OCR adds an invisible text layer so you "
                  "can search, select and copy the text.")
        if not v:
            return
        lang = v["lang"].split(" - ")[0]
        if v["lang2"] != "(none)":
            lang += "+" + v["lang2"].split(" - ")[0]
        new, n = self.run_long("Recognizing text", lambda p: ocr.ocr_document(doc, lang, int(v["dpi"]), v["only"], p))
        if n == 0:
            QMessageBox.information(self, APP_NAME, "No scanned pages found; nothing changed. Untick 'Only pages "
                                    "that are scans' to OCR every page.")
            return
        self.replace_doc(new)
        self.set_status(f"OCR done on {n} pages. Text is now searchable. Save to keep it.")

    def compare_files(self):
        start = self.path or ""
        v = ask(self, "Compare files", [("old", "Old version", "file", start, PDF_FILTER),
                                        ("new", "New version", "file", "", PDF_FILTER)],
                intro="Compares the text word by word and makes a report: a summary, then the old version with "
                      "removed text in red and the new version with added text in green.")
        if not v or not v["old"] or not v["new"]:
            return
        a = pymupdf.open(v["old"])
        b = pymupdf.open(v["new"])
        changes, report = self.run_long("Comparing", lambda p: compare.compare(a, b), busy=True)
        if not changes:
            QMessageBox.information(self, APP_NAME, "The two documents have the same text.")
            return
        if self.maybe_save():
            self._set_doc(pymupdf.open("pdf", report.tobytes()), None)
            self.dirty = True
            self._update_state()
            self.set_status(f"{len(changes)} differences found. Save the report if you want to keep it.")

    def compress(self):
        doc = self.require_doc()
        v = ask(self, "Reduce file size", [("level", "Compression", "choice", "Balanced", list(optimize.LEVELS)),
                                           ("out", "Save smaller copy as", "savefile",
                                            (os.path.splitext(self.path)[0] + "_small.pdf") if self.path
                                            else "small.pdf", PDF_FILTER)])
        if v and v["out"]:
            before, after = self.run_long("Compressing", lambda p: optimize.compress(doc, v["out"], v["level"], p))
            pct = 100 * (1 - after / before) if before else 0
            QMessageBox.information(self, APP_NAME, f"{before / 1024:,.0f} KB → {after / 1024:,.0f} KB "
                                                    f"({pct:.0f}% smaller).\nSaved to {v['out']}")

    def pdfa(self):
        doc = self.require_doc()
        v = ask(self, "Save as PDF/A", [("part", "Standard", "choice", "PDF/A-2b (recommended)",
                                         ["PDF/A-1b", "PDF/A-2b (recommended)", "PDF/A-3b"]),
                                        ("out", "Save as", "savefile",
                                         (os.path.splitext(self.path)[0] + "_pdfa.pdf") if self.path
                                         else "archive.pdf", PDF_FILTER)],
                intro="PDF/A is the ISO standard for long-term archiving. Needs the free Ghostscript app.")
        if not v or not v["out"]:
            return
        part = int(v["part"][6])
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "src.pdf")
            doc.save(src, encryption=pymupdf.PDF_ENCRYPT_NONE)
            self.run_long("Converting to PDF/A", lambda p: standards.to_pdfa(src, v["out"], part), busy=True)
        claim = standards.pdfa_claim(pymupdf.open(v["out"]))
        QMessageBox.information(self, APP_NAME, f"Saved {os.path.basename(v['out'])} ({claim or 'PDF/A'}).")

    def accessibility(self):
        doc = self.require_doc()
        issues = standards.accessibility_check(doc)
        colors = {i: {"Fail": "#fdecea", "Warning": "#fff8e1", "Pass": "#e8f5e9"}[x.severity]
                  for i, x in enumerate(issues)}
        dlg = TableDialog("Accessibility check", ["Result", "Check", "Details"],
                          [[x.severity, x.check, x.detail] for x in issues], self, colors=colors)
        dlg.exec()
        if any(x.fixable and x.severity != "Pass" for x in issues):
            v = ask(self, "Fix what Patra can", [("title", "Document title", "text",
                                                  (doc.metadata or {}).get("title") or
                                                  (Path(self.path).stem if self.path else "")),
                                                 ("lang", "Language", "choice", "en-US",
                                                  ["en-US", "en-GB", "te-IN", "hi-IN", "es-ES", "fr-FR", "de-DE"])],
                    intro="Sets the title, language and form field labels.")
            if v and v["title"]:
                self.modify(lambda d: standards.fix_basic(d, v["title"], v["lang"]))

    # ================================================================ print
    def print_doc(self):
        doc = self.require_doc()
        printer = QPrinter(QPrinter.HighResolution)
        printer.setFromTo(1, doc.page_count)
        dlg = QPrintDialog(printer, self)
        dlg.setMinMax(1, doc.page_count)
        if dlg.exec() != QPrintDialog.Accepted:
            return
        first, last = (printer.fromPage(), printer.toPage()) if printer.fromPage() else (1, doc.page_count)
        painter = QPainter(printer)
        try:
            def work(progress):
                for i, pno in enumerate(range(first - 1, last)):
                    progress(i, last - first + 1)
                    if i:
                        printer.newPage()
                    page = doc[pno]
                    pix = page.get_pixmap(dpi=min(300, printer.resolution()), alpha=False)
                    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
                    area = painter.viewport()
                    size = img.size().scaled(area.size(), Qt.KeepAspectRatio)
                    painter.setViewport(area.x() + (area.width() - size.width()) // 2,
                                        area.y() + (area.height() - size.height()) // 2, size.width(), size.height())
                    painter.setWindow(img.rect())
                    painter.drawImage(0, 0, img)
                    painter.setViewport(area)
                    painter.setWindow(area)
            self.run_long("Printing", work)
        finally:
            painter.end()

    # ================================================================ misc
    def about(self):
        QMessageBox.about(self, f"About {APP_NAME}", f"<h3>{APP_NAME} {__version__}</h3>"
                          "<p>A personal PDF workbench: read, create, edit, organize, convert, OCR, comment, "
                          "compare, forms, signatures, protection, compression and PDF/A.</p>"
                          "<p>Built with open-source software: PyMuPDF/MuPDF (AGPL), Qt for Python (LGPL), "
                          "pdf2docx (MIT), pyHanko (MIT), Tesseract OCR data (Apache 2.0), openpyxl and "
                          "python-pptx (MIT).</p>")

    def _add_recent(self, path):
        rec = [p for p in (self.settings.value("recent") or []) if p != path]
        self.settings.setValue("recent", [path] + rec[:9])
        self._refresh_welcome()

    def _fill_recent(self):
        self.recent_menu.clear()
        for p in self.settings.value("recent") or []:
            if os.path.exists(p):
                self.recent_menu.addAction(self.act(p, lambda p=p: self.open_file(p)))
        if self.recent_menu.isEmpty():
            self.recent_menu.addAction("(none)").setEnabled(False)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if len(paths) == 1:
            self._guard(lambda: self.open_file(paths[0]))
        elif paths:
            self._guard(lambda: self._open_paths_as_new(paths))

    def closeEvent(self, e):
        if self.maybe_save():
            self.settings.setValue("geometry", self.saveGeometry())
            self.settings.setValue("window_state", self.saveState())
            e.accept()
        else:
            e.ignore()


def _open_externally(path: str):
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        import subprocess
        subprocess.Popen(["xdg-open", path])
