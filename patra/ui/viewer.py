"""The page viewer: continuous scrolling, lazy page rendering, zoom, search highlights,
and mouse tools that report rectangles, clicks and pen strokes in PDF coordinates."""
from __future__ import annotations

from collections import OrderedDict

import pymupdf
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QGraphicsPathItem, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsLineItem,
                               QGraphicsScene, QGraphicsView, QGraphicsSimpleTextItem)

GAP = 14          # space between pages, in scene pixels
CACHE_PAGES = 40  # rendered pages kept in memory


class PageView(QGraphicsView):
    regionSelected = Signal(int, object)     # page index, pymupdf.Rect (display coords, points)
    pointClicked = Signal(int, object)       # page index, pymupdf.Point
    strokeFinished = Signal(int, object)     # page index, list of (x, y)
    lineMeasured = Signal(int, object, object)
    currentPageChanged = Signal(int)
    zoomChanged = Signal(float)

    # Tools that drag a rectangle; others click, draw, or pan.
    RECT_TOOLS = {"select_text", "highlight", "underline", "strikeout", "textbox", "rect", "circle", "stamp",
                  "add_text", "add_image", "edit_text", "redact", "link", "signature", "field_text",
                  "field_checkbox", "field_dropdown", "digital_sign", "arrow", "line"}
    CLICK_TOOLS = {"note"}
    STROKE_TOOLS = {"ink"}
    LINE_TOOLS = {"measure"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(QColor("#e9e9ec"))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.doc: pymupdf.Document | None = None
        self.zoom = 1.0
        self.tool = "hand"
        self.items: list[QGraphicsPixmapItem] = []
        self.rendered: OrderedDict[int, float] = OrderedDict()
        self.overlays: list = []
        self._drag_start = None
        self._drag_page = None
        self._rubber = None
        self._stroke: list = []
        self._stroke_item = None
        self._render_timer = QTimer(self, singleShot=True, interval=30, timeout=self._render_visible)
        self.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self._last_page = -1

    # ---------- document ----------
    def set_document(self, doc: pymupdf.Document | None, keep_position: bool = False):
        pos = self.verticalScrollBar().value() if keep_position else 0
        page = self.current_page() if keep_position else 0
        self.doc = doc
        self._layout()
        if keep_position:
            self.verticalScrollBar().setValue(pos)
        if doc and doc.page_count and not keep_position:
            self.go_to_page(min(page, doc.page_count - 1))

    def _layout(self):
        scene = self.scene()
        scene.clear()
        self.items, self.overlays = [], []
        self.rendered.clear()
        if not self.doc:
            return
        y = GAP
        maxw = 0
        for page in self.doc:
            r = page.rect
            w, h = r.width * self.zoom, r.height * self.zoom
            blank = QPixmap(max(1, int(w)), max(1, int(h)))
            blank.fill(Qt.white)
            item = QGraphicsPixmapItem(blank)
            item.setPos(0, y)
            item.setData(0, page.number)
            item.setShapeMode(QGraphicsPixmapItem.BoundingRectShape)
            shadow = QGraphicsRectItem(QRectF(3, y + 3, w, h))
            shadow.setBrush(QColor(0, 0, 0, 35))
            shadow.setPen(Qt.NoPen)
            shadow.setZValue(-1)
            scene.addItem(shadow)
            scene.addItem(item)
            self.items.append(item)
            y += h + GAP
            maxw = max(maxw, w)
        # Center pages horizontally.
        for item in self.items:
            item.setX((maxw - item.pixmap().width()) / 2)
        scene.setSceneRect(QRectF(-GAP, 0, maxw + 2 * GAP, y))
        self._fix_shadows()
        self._render_timer.start()

    def _fix_shadows(self):
        shadows = [i for i in self.scene().items() if isinstance(i, QGraphicsRectItem) and i.zValue() == -1]
        shadows.sort(key=lambda s: s.rect().y())
        for s, item in zip(shadows, self.items):
            r = item.sceneBoundingRect()
            s.setRect(r.translated(3, 3))

    def refresh_pages(self, pages: list[int] | None = None):
        """Re-render pages after their content changed (or all pages)."""
        if not self.doc:
            return
        if pages is None or any(p >= len(self.items) for p in pages) or len(self.items) != self.doc.page_count:
            self.set_document(self.doc, keep_position=True)
            return
        for p in pages:
            self.rendered.pop(p, None)
        self._render_timer.start()

    def _on_scroll(self):
        self._render_timer.start()
        p = self.current_page()
        if p != self._last_page:
            self._last_page = p
            self.currentPageChanged.emit(p)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._render_timer.start()

    def _visible_pages(self) -> list[int]:
        area = self.mapToScene(self.viewport().rect()).boundingRect().adjusted(0, -400, 0, 400)
        return [i for i, it in enumerate(self.items) if it.sceneBoundingRect().intersects(area)]

    def _render_visible(self):
        if not self.doc:
            return
        dpr = self.devicePixelRatioF()
        for i in self._visible_pages():
            if self.rendered.get(i) == self.zoom:
                self.rendered.move_to_end(i)
                continue
            page = self.doc[i]
            pix = page.get_pixmap(matrix=pymupdf.Matrix(self.zoom * dpr, self.zoom * dpr), alpha=False,
                                  annots=True)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
            qp = QPixmap.fromImage(img)
            qp.setDevicePixelRatio(dpr)
            self.items[i].setPixmap(qp)
            self.rendered[i] = self.zoom
            self.rendered.move_to_end(i)
        while len(self.rendered) > CACHE_PAGES:
            old, _ = self.rendered.popitem(last=False)
            it = self.items[old]
            blank = QPixmap(it.pixmap().size())
            blank.setDevicePixelRatio(it.pixmap().devicePixelRatio())
            blank.fill(Qt.white)
            it.setPixmap(blank)

    # ---------- navigation and zoom ----------
    def current_page(self) -> int:
        if not self.items:
            return 0
        center_y = self.mapToScene(self.viewport().rect().center()).y()
        top_y = self.mapToScene(0, 0).y()
        for i, it in enumerate(self.items):
            r = it.sceneBoundingRect()
            if r.bottom() >= top_y + min(80, self.viewport().height() / 3) or r.bottom() >= center_y:
                return i
        return len(self.items) - 1

    def go_to_page(self, index: int, y_offset: float = 0):
        if 0 <= index < len(self.items):
            r = self.items[index].sceneBoundingRect()
            self.verticalScrollBar().setValue(int(r.top() - GAP / 2 + y_offset * self.zoom))
            self._render_timer.start()

    def set_zoom(self, zoom: float):
        zoom = max(0.1, min(8.0, zoom))
        if not self.doc:
            self.zoom = zoom
            return
        page = self.current_page()
        top = self.items[page].sceneBoundingRect().top() if self.items else 0
        offset = (self.mapToScene(0, 0).y() - top) / self.zoom
        self.zoom = zoom
        self._layout()
        self.go_to_page(page, offset)
        self.zoomChanged.emit(zoom)

    def fit_width(self):
        if self.doc and self.doc.page_count:
            w = max(p.rect.width for p in self.doc.pages(0, min(self.doc.page_count, 5)))
            self.set_zoom((self.viewport().width() - 3 * GAP) / w)

    def fit_page(self):
        if self.doc and self.doc.page_count:
            r = self.doc[self.current_page()].rect
            self.set_zoom(min((self.viewport().width() - 3 * GAP) / r.width,
                              (self.viewport().height() - 2 * GAP) / r.height))

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.zoom * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15))
            e.accept()
        else:
            super().wheelEvent(e)

    # ---------- overlays (search hits, measurements) ----------
    def clear_overlays(self):
        for o in self.overlays:
            if o.scene():
                self.scene().removeItem(o)
        self.overlays = []

    def show_hits(self, hits: list[tuple[int, pymupdf.Rect]], current: int = -1):
        self.clear_overlays()
        for n, (pno, rect) in enumerate(hits):
            it = QGraphicsRectItem(self._to_scene_rect(pno, rect))
            color = QColor(255, 140, 0, 110) if n == current else QColor(255, 230, 0, 90)
            it.setBrush(color)
            it.setPen(Qt.NoPen)
            it.setZValue(5)
            self.scene().addItem(it)
            self.overlays.append(it)
        if 0 <= current < len(hits):
            pno, rect = hits[current]
            self.centerOn(self._to_scene_rect(pno, rect).center())

    def _to_scene_rect(self, pno: int, rect: pymupdf.Rect) -> QRectF:
        """PDF display rect (points) -> scene rect."""
        item = self.items[pno]
        z = self.zoom
        return QRectF(item.x() + rect.x0 * z, item.y() + rect.y0 * z, rect.width * z, rect.height * z)

    # ---------- tools ----------
    def set_tool(self, tool: str):
        self.tool = tool
        self.setDragMode(QGraphicsView.ScrollHandDrag if tool == "hand" else QGraphicsView.NoDrag)
        cursor = {"hand": Qt.OpenHandCursor, "select_text": Qt.IBeamCursor, "note": Qt.PointingHandCursor}.get(
            tool, Qt.CrossCursor)
        self.viewport().setCursor(cursor)

    def _page_at(self, scene_pt: QPointF) -> int | None:
        for i, it in enumerate(self.items):
            if it.sceneBoundingRect().contains(scene_pt):
                return i
        return None

    def _to_pdf(self, pno: int, scene_pt: QPointF) -> pymupdf.Point:
        it = self.items[pno]
        return pymupdf.Point((scene_pt.x() - it.x()) / self.zoom, (scene_pt.y() - it.y()) / self.zoom)

    def mousePressEvent(self, e):
        if self.tool == "hand" or e.button() != Qt.LeftButton or not self.doc:
            return super().mousePressEvent(e)
        sp = self.mapToScene(e.position().toPoint())
        pno = self._page_at(sp)
        if pno is None:
            return
        self._drag_page, self._drag_start = pno, sp
        if self.tool in self.CLICK_TOOLS:
            self.pointClicked.emit(pno, self._to_pdf(pno, sp))
            self._drag_start = None
        elif self.tool in self.STROKE_TOOLS:
            self._stroke = [sp]
            self._stroke_item = QGraphicsPathItem()
            self._stroke_item.setPen(QPen(QColor("#1565c0"), 2))
            self._stroke_item.setZValue(6)
            self.scene().addItem(self._stroke_item)
        elif self.tool in self.LINE_TOOLS:
            self._rubber = QGraphicsLineItem()
            self._rubber.setPen(QPen(QColor("#d81b60"), 1.5, Qt.DashLine))
            self._rubber.setZValue(6)
            self.scene().addItem(self._rubber)
        else:
            self._rubber = QGraphicsRectItem()
            self._rubber.setPen(QPen(QColor("#1e88e5"), 1, Qt.DashLine))
            self._rubber.setBrush(QColor(30, 136, 229, 40))
            self._rubber.setZValue(6)
            self.scene().addItem(self._rubber)

    def mouseMoveEvent(self, e):
        if self._drag_start is None:
            return super().mouseMoveEvent(e)
        sp = self.mapToScene(e.position().toPoint())
        page_rect = self.items[self._drag_page].sceneBoundingRect()
        sp = QPointF(min(max(sp.x(), page_rect.left()), page_rect.right()),
                     min(max(sp.y(), page_rect.top()), page_rect.bottom()))
        if self._stroke_item is not None:
            self._stroke.append(sp)
            path = QPainterPath(self._stroke[0])
            for p in self._stroke[1:]:
                path.lineTo(p)
            self._stroke_item.setPath(path)
        elif isinstance(self._rubber, QGraphicsLineItem):
            self._rubber.setLine(self._drag_start.x(), self._drag_start.y(), sp.x(), sp.y())
        elif self._rubber is not None:
            self._rubber.setRect(QRectF(self._drag_start, sp).normalized())

    def mouseReleaseEvent(self, e):
        if self._drag_start is None:
            return super().mouseReleaseEvent(e)
        pno = self._drag_page
        sp = self.mapToScene(e.position().toPoint())
        if self._stroke_item is not None:
            pts = [self._to_pdf(pno, p) for p in self._stroke]
            self.scene().removeItem(self._stroke_item)
            self._stroke_item = None
            if len(pts) > 1:
                self.strokeFinished.emit(pno, [(p.x, p.y) for p in pts])
        elif isinstance(self._rubber, QGraphicsLineItem):
            line = self._rubber.line()
            self.scene().removeItem(self._rubber)
            self.lineMeasured.emit(pno, self._to_pdf(pno, line.p1()), self._to_pdf(pno, line.p2()))
        elif self._rubber is not None:
            r = self._rubber.rect()
            self.scene().removeItem(self._rubber)
            a, b = self._to_pdf(pno, r.topLeft()), self._to_pdf(pno, r.bottomRight())
            rect = pymupdf.Rect(a, b)
            if rect.width < 4 or rect.height < 4:
                # A click instead of a drag: use a default-size box at that spot.
                rect = pymupdf.Rect(a.x, a.y, a.x + 180, a.y + 40)
                rect.small = True  # type: ignore[attr-defined]
            self.regionSelected.emit(pno, rect)
        self._rubber = None
        self._drag_start = None

    def add_label(self, pno: int, at: pymupdf.Point, text: str):
        it = self.items[pno]
        label = QGraphicsSimpleTextItem(text)
        label.setBrush(QBrush(QColor("#d81b60")))
        label.setPos(it.x() + at.x * self.zoom + 6, it.y() + at.y * self.zoom - 18)
        label.setZValue(7)
        self.scene().addItem(label)
        self.overlays.append(label)
