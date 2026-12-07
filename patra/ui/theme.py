"""Patra's look: light and dark themes, one accent color, rounded controls, and theme-aware icons."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

ACCENT_LIGHT = "#0e7c86"
ACCENT_DARK = "#35b9c2"

THEMES = {
    "light": {
        "window": "#f5f6f8", "surface": "#ffffff", "surface2": "#eef0f3", "hover": "#e7eaee",
        "border": "#e1e4e8", "text": "#1c2026", "muted": "#647080", "accent": ACCENT_LIGHT,
        "accent_hover": "#0b6a73", "accent_text": "#ffffff", "accent_soft": "rgba(14,124,134,0.13)",
        "canvas": "#e8eaee", "thumbs_bg": "#eceef1", "danger": "#c62828", "shadow": QColor(20, 30, 40, 28),
    },
    "dark": {
        "window": "#15171b", "surface": "#1d2026", "surface2": "#262a31", "hover": "#2c313a",
        "border": "#2e333b", "text": "#e6e8eb", "muted": "#99a3b0", "accent": ACCENT_DARK,
        "accent_hover": "#55c9d1", "accent_text": "#0b1416", "accent_soft": "rgba(53,185,194,0.18)",
        "canvas": "#101215", "thumbs_bg": "#1d2026", "danger": "#ef5350", "shadow": QColor(0, 0, 0, 90),
    },
}


class Theme:
    """Holds the active theme and hands out icons that recolor when the theme changes."""

    def __init__(self):
        self.mode = "light"
        self._icon_users: list[tuple[object, str, str]] = []

    @property
    def c(self) -> dict:
        return THEMES[self.mode]

    def resolve(self, choice: str) -> str:
        if choice in ("light", "dark"):
            return choice
        try:
            scheme = QGuiApplication.styleHints().colorScheme()
            return "dark" if scheme == Qt.ColorScheme.Dark else "light"
        except Exception:  # noqa: BLE001  older Qt
            return "light"

    def apply(self, app: QApplication, choice: str = "system") -> None:
        self.mode = self.resolve(choice)
        c = self.c
        app.setStyle("Fusion")
        app.setFont(ui_font())
        pal = QPalette()
        for role, key in ((QPalette.Window, "window"), (QPalette.Base, "surface"),
                          (QPalette.AlternateBase, "surface2"), (QPalette.Button, "surface"),
                          (QPalette.ToolTipBase, "surface"), (QPalette.WindowText, "text"), (QPalette.Text, "text"),
                          (QPalette.ButtonText, "text"), (QPalette.ToolTipText, "text"),
                          (QPalette.Highlight, "accent"), (QPalette.HighlightedText, "accent_text"),
                          (QPalette.PlaceholderText, "muted"), (QPalette.Link, "accent")):
            pal.setColor(role, QColor(c[key]))
        pal.setColor(QPalette.Disabled, QPalette.Text, QColor(c["muted"]))
        pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(c["muted"]))
        pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(c["muted"]))
        app.setPalette(pal)
        app.setStyleSheet(stylesheet(c, _glyphs(self.mode, c)))
        self._recolor()

    # ---- icons ----
    def icon(self, name: str, role: str = "text"):
        import qtawesome as qta
        c = self.c
        base = c["accent"] if role == "accent" else (c["accent_text"] if role == "on_accent" else c["text"])
        return qta.icon(f"mdi6.{name}", color=base, color_active=base, color_on=c["accent"],
                        color_on_active=c["accent"], color_disabled=c["muted"])

    def bind(self, target, name: str, role: str = "text"):
        """Give target (QAction/QAbstractButton) an icon that follows theme changes."""
        target.setIcon(self.icon(name, role))
        self._icon_users.append((target, name, role))
        return target

    def _recolor(self):
        alive = []
        for target, name, role in self._icon_users:
            try:
                target.setIcon(self.icon(name, role))
                alive.append((target, name, role))
            except RuntimeError:  # widget already deleted
                pass
        self._icon_users = alive


def ui_font() -> QFont:
    families = ["Segoe UI Variable Text", "Segoe UI"] if sys.platform == "win32" else ["Inter", "Noto Sans",
                                                                                         "Helvetica Neue"]
    f = QFont()
    f.setFamilies(families)
    f.setPointSizeF(9.75 if sys.platform == "win32" else 9.5)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def _glyphs(mode: str, c: dict) -> dict:
    """Small SVG arrows and tick marks in the theme's colors, for dropdowns, spin boxes and checkboxes."""
    import os
    import tempfile
    folder = os.path.join(tempfile.gettempdir(), f"patra-ui-{mode}")
    os.makedirs(folder, exist_ok=True)
    shapes = {
        "down": ('<path d="M4 6l4 4 4-4" fill="none" stroke="{col}" stroke-width="1.8" '
                 'stroke-linecap="round" stroke-linejoin="round"/>', c["muted"]),
        "up": ('<path d="M4 10l4-4 4 4" fill="none" stroke="{col}" stroke-width="1.8" '
               'stroke-linecap="round" stroke-linejoin="round"/>', c["muted"]),
        "check": ('<path d="M3.5 8.5l3 3 6-7" fill="none" stroke="{col}" stroke-width="2.2" '
                  'stroke-linecap="round" stroke-linejoin="round"/>', c["accent_text"]),
    }
    out = {}
    for name, (body, col) in shapes.items():
        path = os.path.join(folder, f"{name}.svg")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">'
                    f'{body.format(col=col)}</svg>')
        out[name] = path.replace("\\", "/")
    return out


def stylesheet(c: dict, g: dict | None = None) -> str:
    g = g or {"down": "", "up": "", "check": ""}
    return f"""
* {{ outline: 0; }}
QMainWindow, QDialog {{ background: {c['window']}; }}
QWidget {{ color: {c['text']}; }}
QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']};
           border-radius: 6px; padding: 5px 8px; }}

/* Menus */
QMenuBar {{ background: {c['window']}; border: none; padding: 2px 6px; }}
QMenuBar::item {{ background: transparent; padding: 5px 10px; border-radius: 6px; }}
QMenuBar::item:selected {{ background: {c['hover']}; }}
QMenu {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 28px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
QMenu::item:disabled {{ color: {c['muted']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 8px; }}

/* Toolbars */
QToolBar {{ background: {c['window']}; border: none; spacing: 2px; padding: 4px 6px; }}
QToolBar#header {{ border-bottom: 1px solid {c['border']}; padding: 6px 10px; }}
QToolBar#rail {{ background: {c['surface']}; border-right: 1px solid {c['border']}; padding: 6px 4px; spacing: 1px; }}
QToolBar#rail QToolButton {{ padding: 5px; margin: 0px 1px; }}
QToolBar#rail::separator {{ margin: 4px 6px; }}
QToolBar::separator {{ background: {c['border']}; width: 1px; height: 1px; margin: 6px 6px; }}
QToolButton {{ background: transparent; border: none; border-radius: 8px; padding: 6px; }}
QToolButton:hover {{ background: {c['hover']}; }}
QToolButton:pressed {{ background: {c['surface2']}; }}
QToolButton:checked {{ background: {c['accent_soft']}; color: {c['accent']}; }}
QToolButton:disabled {{ color: {c['muted']}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QToolBar#header QToolButton {{ padding: 6px 10px; }}
QLabel#appTitle {{ font-size: 13pt; font-weight: 600; padding: 0 6px 0 2px; }}
QLabel#docTitle {{ color: {c['muted']}; padding-left: 4px; }}

/* Buttons */
QPushButton {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 8px;
              padding: 7px 14px; }}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:pressed {{ background: {c['surface2']}; }}
QPushButton:default, QPushButton[primary="true"] {{ background: {c['accent']}; color: {c['accent_text']};
              border: 1px solid {c['accent']}; font-weight: 600; }}
QPushButton:default:hover, QPushButton[primary="true"]:hover {{ background: {c['accent_hover']};
              border-color: {c['accent_hover']}; }}
QPushButton:flat {{ border: none; background: transparent; }}
QPushButton:flat:hover {{ background: {c['hover']}; }}
QPushButton:disabled {{ color: {c['muted']}; }}

/* Inputs */
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 6px 9px;
    selection-background-color: {c['accent']}; selection-color: {c['accent_text']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {c['accent']}; }}
QLineEdit#search {{ background: {c['surface2']}; border: 1px solid transparent; border-radius: 16px;
                   padding: 6px 12px; min-height: 20px; }}
QLineEdit#search:focus {{ background: {c['surface']}; border: 1px solid {c['accent']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{g['down']}"); width: 14px; height: 14px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    border: none; width: 18px; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{g['up']}"); width: 12px; height: 12px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{g['down']}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 8px;
    selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; padding: 4px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {c['muted']};
                       background: {c['surface']}; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; image: url("{g['check']}"); }}

/* Panels */
QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{ background: {c['surface']}; padding: 9px 12px; font-weight: 600;
                     border-bottom: 1px solid {c['border']}; }}
QListWidget, QTreeWidget, QTableWidget {{ background: {c['surface']}; border: none; }}
QListWidget#thumbs {{ background: {c['thumbs_bg']}; padding: 6px; }}
QListWidget#thumbs::item {{ border-radius: 10px; padding: 6px 4px; margin: 2px 6px; color: {c['muted']}; }}
QListWidget#thumbs::item:hover {{ background: {c['hover']}; }}
QListWidget#thumbs::item:selected {{ background: {c['accent_soft']}; color: {c['accent']}; }}
QListWidget::item, QTreeWidget::item {{ padding: 6px 4px; border-radius: 6px; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {c['hover']}; }}
QTableWidget {{ gridline-color: {c['border']}; selection-background-color: {c['accent_soft']};
               selection-color: {c['text']}; }}
QHeaderView::section {{ background: {c['surface']}; color: {c['muted']}; border: none;
                       border-bottom: 1px solid {c['border']}; padding: 6px; font-weight: 600; }}
QTabWidget::pane {{ border: none; background: {c['surface']}; }}
QTabBar {{ background: {c['surface']}; }}
QTabBar::tab {{ background: transparent; color: {c['muted']}; padding: 7px 9px; margin: 6px 1px 4px 1px;
               border-radius: 8px; }}
QTabBar::tab:hover {{ background: {c['hover']}; color: {c['text']}; }}
QTabBar::tab:selected {{ background: {c['accent_soft']}; color: {c['accent']}; font-weight: 600; }}
QSplitter::handle {{ background: {c['border']}; }}

/* Scrollbars */
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle {{ background: {c['border']}; border-radius: 4px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: {c['muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none;
    border: none; width: 0; height: 0; }}

/* Status bar */
QStatusBar {{ background: {c['window']}; border-top: 1px solid {c['border']}; color: {c['muted']}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {c['muted']}; padding: 0 6px; }}
QWidget#zoomPill {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 15px; }}
QWidget#zoomPill QToolButton {{ padding: 3px; border-radius: 12px; }}
QWidget#zoomPill QComboBox, QWidget#zoomPill QSpinBox {{ border: none; background: transparent; padding: 2px 4px; }}

/* Welcome screen */
QWidget#welcome {{ background: {c['window']}; }}
QLabel#welcomeTitle {{ font-size: 24pt; font-weight: 700; }}
QLabel#welcomeSub {{ color: {c['muted']}; font-size: 11pt; }}
QLabel#sectionLabel {{ color: {c['muted']}; font-weight: 600; letter-spacing: 0.5px; }}
QPushButton#card {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px;
                   padding: 14px 16px; text-align: left; font-weight: 600; }}
QPushButton#card:hover {{ border-color: {c['accent']}; background: {c['surface']}; }}
QPushButton#recent {{ background: transparent; border: none; border-radius: 8px; padding: 9px 12px;
                     text-align: left; }}
QPushButton#recent:hover {{ background: {c['hover']}; }}
QFrame#dropZone {{ border: 2px dashed {c['border']}; border-radius: 16px; background: {c['surface']}; }}

QProgressBar {{ background: {c['surface2']}; border: none; border-radius: 4px; height: 8px; text-align: center; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 4px; }}
"""
