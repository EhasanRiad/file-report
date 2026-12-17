"""ফাইল ম্যানেজার — Qt UI (v3.1, Apple-style redesign).

Smoothness comes from four things:
  * search runs on an in-memory index (core.MemIndex) on every keystroke,
    coalesced to one run per event-loop turn, no debounce timer;
  * the file list is a virtualised QListView + one painting delegate
    (no per-row widgets, no QTableWidget items, no drop-shadow effects);
  * wheel scrolling, panel toggles, the search field and the filter
    control are animated;
  * the window uses the native frame, no translucent top-level window.
"""
import os
import shutil
import subprocess
import sys
import threading
import time

from PySide6.QtCore import (QAbstractListModel, QByteArray, QEasingCurve, QEvent,
                            QFileSystemWatcher, QMimeData, QModelIndex, QPointF,
                            QRectF, QSize, Qt, QThread, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics,
                           QGuiApplication, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPalette, QPen, QPixmap,
                           QTextCharFormat, QTextLayout, QTextOption)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListView, QMainWindow, QMenu, QMessageBox,
                               QProgressBar, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QStyle,
                               QStyledItemDelegate, QToolButton, QVBoxLayout,
                               QWidget)

import core
from core import Entry

# --------------------------------------------------------------------- theme
LIGHT = dict(
    bg="#FFFFFF", side="#F3F3F6", bg2="#F2F2F7", label="#1D1D1F",
    label2="#6B6B70", label3="#B8B8BE", line="#E4E4E9", fill="#E3E3E8",
    fill2="#EFEFF2", seg="#EBEBEF", segsel="#FFFFFF", accent="#007AFF",
    accent_fill="#0071EC", accent_text="#0062CE", tint="#E2EEFD",
    ok="#1F7A38", okdot="#34C759", danger="#C9261D", danger_tint="#FCE9E8",
    hover="#F2F2F5", scroll="#C9C9CE")
DARK = dict(
    bg="#1C1C1E", side="#262629", bg2="#2C2C2E", label="#F5F5F7",
    label2="#A1A1A8", label3="#5E5E64", line="#3A3A3E", fill="#3A3A3D",
    fill2="#2E2E31", seg="#2E2E31", segsel="#636366", accent="#0A84FF",
    accent_fill="#0974DF", accent_text="#3F9EFF", tint="#12304F",
    ok="#30D158", okdot="#30D158", danger="#FF6961", danger_tint="#3A2220",
    hover="#2A2A2D", scroll="#58585C")
T = dict(LIGHT)          # current theme (mutated in place, delegates read it)

KIND_COLORS = ["#1A73E8", "#5A50D8", "#D0245F", "#8A3FC4",
               "#D4351C", "#B36200", "#5B6270", "#6B7280"]
KIND_ICON = ["folder", "doc", "image", "video", "audio", "zip", "prog", "file"]
IMAGE_EXTS = core.CATEGORIES["ছবি"] - {".svg", ".ico", ".heic"}
TEXT_EXTS = {".txt", ".md", ".csv", ".log", ".json", ".py", ".html", ".xml"}
FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Hind Siliguri", "Nirmala UI"]

ICONS = {
    "folder": '<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2.5h7.5A2.5 2.5 0 0 1 21 10v7.5a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5z"/>',
    "doc": '<path d="M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
    "file": '<path d="M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M14 3v5h5"/>',
    "image": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="M4 17l5-4.5 4 3.5 3-2.5 4 3.5"/>',
    "video": '<rect x="3" y="5.5" width="18" height="13" rx="3"/><path d="M10.5 9.5v5l4-2.5z"/>',
    "audio": '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>',
    "zip": '<path d="M4 8h16v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z"/><path d="M3 4h18v4H3zM10 12h4"/>',
    "prog": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.6"/>',
    "home": '<path d="M4 11l8-7 8 7M6 10v9a1 1 0 0 0 1 1h3.5v-5h3v5H17a1 1 0 0 0 1-1v-9"/>',
    "download": '<path d="M12 4v11M7.5 11l4.5 4.5 4.5-4.5M5 20h14"/>',
    "desktop": '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8 20h8M12 16.5V20"/>',
    "star": '<path d="M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.7L12 16.9 6.9 19.5l1-5.7-4.1-4 5.7-.8z"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "disk": '<rect x="3" y="13" width="18" height="6" rx="2"/><path d="M3 13l2.5-7h13L21 13M7 16h.01"/>',
    "copy": '<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5V6.5a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    "left": '<path d="M15 5l-7 7 7 7"/>',
    "right": '<path d="M9 5l7 7-7 7"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "sidebar": '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M9.5 5v14"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "play": '<path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/>',
    "dup": '<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5V6.5a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>',
    "wand": '<path d="M5 19L16 8M14 6l1-2 1 2 2 1-2 1-1 2-1-2-2-1zM18 13l.6-1.2.6 1.2 1.2.6-1.2.6-.6 1.2-.6-1.2-1.2-.6z"/>',
    "report": '<path d="M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M14 3v5h5M9 17v-3M12 17v-5M15 17v-2"/>',
}
_ICON_CACHE = {}


def icon_pixmap(name, size, color, dpr=1.0):
    key = (name, size, color, dpr)
    pm = _ICON_CACHE.get(key)
    if pm is None:
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
               f'fill="none" stroke="{color}" color="{color}" stroke-width="1.75" '
               f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')
        renderer = QSvgRenderer(QByteArray(svg.encode()))
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.fill(Qt.transparent)
        pm.setDevicePixelRatio(dpr)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        renderer.render(p, QRectF(0, 0, size, size))
        p.end()
        _ICON_CACHE[key] = pm
    return pm


def qicon(name, size, color):
    return QIcon(icon_pixmap(name, size, color, 2.0))


def tile_pixmap(kind, size, selected, dpr):
    key = ("tile", kind, size, selected, dpr)
    pm = _ICON_CACHE.get(key)
    if pm is None:
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.fill(Qt.transparent)
        pm.setDevicePixelRatio(dpr)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 62) if selected else QColor(KIND_COLORS[kind]))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * .28, size * .28)
        g = size * .58
        p.drawPixmap(QPointF((size - g) / 2, (size - g) / 2),
                     icon_pixmap(KIND_ICON[kind], int(g), "#FFFFFF", dpr))
        p.end()
        _ICON_CACHE[key] = pm
    return pm


def ui_font(px=14, weight=400):
    f = QFont()
    f.setFamilies(FAMILIES)
    f.setPixelSize(px)
    f.setWeight(QFont.Weight(weight))
    return f


def load_fonts():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for name in ("HindSiliguri-Regular.ttf", "HindSiliguri-Medium.ttf",
                 "HindSiliguri-SemiBold.ttf", "HindSiliguri-Bold.ttf"):
        p = os.path.join(base, "fonts", name)
        if os.path.exists(p):
            QFontDatabase.addApplicationFont(p)


BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def bn(n):
    return f"{n:,}".translate(BN_DIGITS)


def build_palette():
    pal = QPalette()
    roles = {
        QPalette.Window: T["bg"], QPalette.WindowText: T["label"],
        QPalette.Base: T["bg"], QPalette.AlternateBase: T["bg2"],
        QPalette.Text: T["label"], QPalette.Button: T["fill2"],
        QPalette.ButtonText: T["label"], QPalette.ToolTipBase: T["bg"],
        QPalette.ToolTipText: T["label"], QPalette.PlaceholderText: T["label2"],
        QPalette.Highlight: T["accent_fill"], QPalette.HighlightedText: "#FFFFFF",
        QPalette.Link: T["accent_text"], QPalette.Mid: T["line"],
        QPalette.Dark: T["label2"], QPalette.Light: T["bg"],
    }
    for role, colour in roles.items():
        pal.setColor(role, QColor(colour))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(T["label3"]))
    return pal


def build_qss():
    t = T
    return f"""
QWidget {{ color: {t['label']}; font-size: 14px; }}
#root, #main, #inspector, QDialog, QMessageBox, QInputDialog {{ background: {t['bg']}; }}
#side {{ background: {t['side']}; border-right: 1px solid {t['line']}; }}
#sideInner {{ background: {t['side']}; }}
#inspector {{ border-left: 1px solid {t['line']}; }}
#toolbar {{ background: {t['bg']}; border-bottom: 1px solid {t['line']}; }}
#strip, #tabbar, #listArea {{ background: {t['bg']}; }}
#headbar {{ background: {t['bg']}; border-bottom: 1px solid {t['line']}; }}
#status {{ background: {t['bg']}; border-top: 1px solid {t['line']}; }}
QLabel {{ background: transparent; }}
QLabel#muted, QLabel#sum {{ color: {t['label2']}; font-size: 13px; }}
QLabel#section {{ color: {t['label2']}; font-size: 12px; font-weight: 600; }}
QLabel#statusText {{ color: {t['ok']}; font-size: 12px; font-weight: 500; }}
QLabel#statusRight {{ color: {t['label2']}; font-size: 12px; }}
QLabel#badge {{ color: {t['label2']}; font-size: 12px; }}
QLabel#kbd {{ color: {t['label2']}; background: {t['fill']}; border-radius: 5px;
    padding: 0 6px; font-size: 12px; }}
QLabel#cur {{ font-weight: 600; font-size: 15px; }}
QLabel#h3 {{ font-weight: 600; font-size: 16px; }}
QLabel#emptyTitle {{ font-weight: 600; font-size: 17px; }}
QToolButton#ib {{ background: transparent; border: none; border-radius: 8px;
    min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px; }}
QToolButton#ib:hover {{ background: {t['fill2']}; }}
QToolButton#ib:disabled {{ background: transparent; }}
QToolButton#ib:checked {{ background: transparent; }}
QToolButton#clearBtn {{ background: {t['label3']}; border: none; border-radius: 9px;
    min-width: 18px; max-width: 18px; min-height: 18px; max-height: 18px; }}
QPushButton#crumb {{ background: transparent; border: none; border-radius: 6px;
    padding: 2px 6px; color: {t['label2']}; }}
QPushButton#crumb:hover {{ background: {t['fill2']}; color: {t['label']}; }}
QFrame#searchField {{ background: {t['fill2']}; border: 1px solid transparent; border-radius: 10px; }}
QFrame#searchField[focused="true"] {{ background: {t['bg']}; border: 1px solid {t['accent']}; }}
QLineEdit#searchEdit {{ background: transparent; border: none; padding: 0; font-size: 14px; }}
QPushButton#tool {{ background: transparent; border: none; border-radius: 8px;
    padding: 0 12px; min-height: 28px; font-weight: 500; }}
QPushButton#tool:hover {{ background: {t['fill2']}; }}
QPushButton#pri {{ background: {t['accent_fill']}; color: white; border: none;
    border-radius: 8px; padding: 0 16px; min-height: 30px; font-weight: 500; }}
QPushButton#pri:hover {{ background: {t['accent_text']}; }}
QPushButton#sec {{ background: {t['fill2']}; border: none; border-radius: 8px;
    padding: 0 14px; min-height: 30px; font-weight: 500; }}
QPushButton#sec:hover {{ background: {t['fill']}; }}
QPushButton#danger {{ background: transparent; color: {t['danger']}; border: none;
    border-radius: 8px; padding: 0 8px; min-height: 30px; font-weight: 500; }}
QPushButton#danger:hover {{ background: {t['danger_tint']}; }}
QPushButton#side {{ background: transparent; border: none; border-radius: 8px;
    padding: 0 10px; min-height: 30px; text-align: left; }}
QPushButton#side:hover {{ background: {t['fill2']}; }}
QPushButton#side[active="true"] {{ background: {t['tint']}; color: {t['accent_text']}; font-weight: 500; }}
QPushButton#tab {{ background: transparent; border: none; border-radius: 7px;
    padding: 0 10px; min-height: 26px; color: {t['label2']}; }}
QPushButton#tab[active="true"] {{ background: {t['fill2']}; color: {t['label']}; font-weight: 500; }}
QPushButton#hb {{ background: transparent; border: none; text-align: left; padding: 0;
    color: {t['label2']}; font-size: 12px; font-weight: 600; }}
QPushButton#hb:hover {{ color: {t['label']}; }}
QPushButton#hb[on="true"] {{ color: {t['label']}; }}
QPushButton#chip {{ background: {t['fill2']}; border: none; border-radius: 12px;
    padding: 0 12px; min-height: 24px; }}
QProgressBar {{ background: {t['fill']}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {t['accent_fill']}; border-radius: 3px; }}
QListView {{ background: transparent; border: none; outline: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['scroll']}; border-radius: 3px; min-height: 40px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['scroll']}; border-radius: 3px; min-width: 40px; }}
QScrollArea {{ background: transparent; border: none; }}
QMenu {{ background: {t['bg']}; border: 1px solid {t['line']}; border-radius: 10px; padding: 5px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {t['accent_fill']}; color: white; }}
QMenu::item:disabled {{ color: {t['label3']}; }}
QMenu::separator {{ height: 1px; background: {t['line']}; margin: 4px 8px; }}
QLineEdit {{ background: {t['bg']}; color: {t['label']}; border: 1px solid {t['line']};
    border-radius: 8px; padding: 5px 9px; selection-background-color: {t['accent_fill']}; }}
QDialog QPushButton {{ background: {t['fill2']}; color: {t['label']}; border: none;
    border-radius: 8px; padding: 6px 18px; min-width: 80px; }}
QDialog QPushButton:hover {{ background: {t['fill']}; }}
QDialog QPushButton:default {{ background: {t['accent_fill']}; color: white; }}
QMessageBox QLabel {{ color: {t['label']}; }}
QToolTip {{ background: {t['bg']}; color: {t['label']}; border: 1px solid {t['line']};
    border-radius: 6px; padding: 4px 8px; font-size: 12px; }}
"""


def apply_theme(app, dark):
    T.clear()
    T.update(DARK if dark else LIGHT)
    _ICON_CACHE.clear()
    app.setPalette(build_palette())
    app.setStyleSheet(build_qss())


def system_is_dark():
    forced = os.environ.get("FMQT_THEME", "").lower()
    if forced in ("dark", "light"):
        return forced == "dark"
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return False


# ------------------------------------------------------------------ helpers
def col_layout(width):
    """Column geometry shared by the header and every row (same breakpoints
    as the HTML demo). Returns (name_x, name_w, {key: (x, w)})."""
    pad = 18
    spec = ([("kind", 104), ("size", 84), ("date", 124)] if width >= 680 else
            [("size", 76), ("date", 100)] if width >= 470 else [("size", 72)])
    x, cols = width - pad, {}
    for key, w in spec:
        cols[key] = (x - w, w)
        x -= w + 12
    return pad, max(40, x - pad), cols


def draw_text(p, rect, text, font, color, ranges=(), hl_color=None, right=False):
    """Elided single-line text with optional highlighted ranges. Uses
    QTextLayout so Bengali conjuncts keep their shaping across a highlight."""
    el = QFontMetrics(font).elidedText(text, Qt.ElideRight, int(rect.width()))
    tl = QTextLayout(el, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.NoWrap)
    tl.setTextOption(opt)
    fmts = []
    lim = len(el) - 1 if el != text else len(el)
    for a, b in ranges:
        if a >= lim:
            continue
        fr = QTextLayout.FormatRange()
        fr.start, fr.length = a, min(b, lim) - a
        cf = QTextCharFormat()
        cf.setFontWeight(600)
        cf.setForeground(QColor(hl_color or color))
        fr.format = cf
        fmts.append(fr)
    tl.setFormats(fmts)
    tl.beginLayout()
    line = tl.createLine()
    line.setLineWidth(rect.width() + 4)
    tl.endLayout()
    line.setPosition(QPointF(0, 0))
    x = rect.x()
    if right:
        x = rect.right() - line.naturalTextWidth()
    p.setPen(QColor(color))
    tl.draw(p, QPointF(x, rect.y() + (rect.height() - line.height()) / 2))


def short_path(folder, home):
    if folder == home or folder.startswith(home + os.sep):
        folder = "হোম" + folder[len(home):]
    return " › ".join(s for s in folder.replace("\\", "/").split("/") if s)


# -------------------------------------------------------------------- model
class EntryModel(QAbstractListModel):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.entries = []
        self.toks = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.entries)

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and index.isValid():
            return self.entries[index.row()].name
        return None

    def flags(self, index):
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        loc = self.win.tabs[self.win.active_tab]["loc"] if self.win.tabs else None
        if index.isValid() and loc and loc[0] != "zip":
            base |= Qt.ItemIsDragEnabled
        return base

    def mimeTypes(self):
        return ["text/uri-list"]

    def mimeData(self, indexes):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(self.entries[i.row()].path) for i in indexes])
        return mime

    def set_entries(self, entries, toks=()):
        self.beginResetModel()
        self.entries = entries
        self.toks = list(toks)
        self.endResetModel()


class RowDelegate(QStyledItemDelegate):
    """Paints a whole row (tile, name, optional path line, date, size, type)."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.f_name = ui_font(14)
        self.f_path = ui_font(12)
        self.f_col = ui_font(13)

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), self.win.row_h)

    def paint(self, p, option, index):
        w = self.win
        e = w.model.entries[index.row()]
        two = w.two_line
        sel = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        r = QRectF(option.rect)
        card = r.adjusted(8, 0, -8, 0)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if sel:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T["accent_fill"] if w.isActiveWindow() else T["fill"]))
            p.drawRoundedRect(card, 9, 9)
        elif hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T["hover"]))
            p.drawRoundedRect(card, 9, 9)
        on_accent = sel and w.isActiveWindow()
        main = "#FFFFFF" if on_accent else T["label"]
        sub = "#FFFFFF" if on_accent else T["label2"]
        kind = core.kind_of(e.ext, e.is_dir)
        ts = 32 if two else 24
        dpr = p.device().devicePixelRatioF()
        ty = r.y() + (r.height() - ts) / 2
        p.drawPixmap(QPointF(r.x() + 18, ty), tile_pixmap(kind, ts, on_accent, dpr))
        name_x, name_w, cols = col_layout(int(r.width()))
        tx = r.x() + name_x + ts + 10
        tw = name_w - ts - 10
        ranges = core.highlight_ranges(e.name, w.model.toks) if w.model.toks else ()
        hl = "#FFFFFF" if on_accent else T["accent_text"]
        if two:
            draw_text(p, QRectF(tx, r.y() + 7, tw, 20), e.name, self.f_name, main, ranges, hl)
            draw_text(p, QRectF(tx, r.y() + 27, tw, 17),
                      short_path(os.path.dirname(e.path.rstrip("\\/")) if not e.is_dir
                                 or w.tabs[w.active_tab]["loc"][0] != "smart"
                                 else os.path.dirname(e.path), w.home),
                      self.f_path, sub)
        else:
            draw_text(p, QRectF(tx, r.y(), tw, r.height()), e.name, self.f_name, main, ranges, hl)
        cy, ch = r.y(), r.height()
        if "date" in cols:
            x, cw = cols["date"]
            draw_text(p, QRectF(r.x() + x, cy, cw, ch), core.fmt_date(e.mtime), self.f_col, sub)
        if "size" in cols:
            x, cw = cols["size"]
            draw_text(p, QRectF(r.x() + x, cy, cw, ch),
                      "—" if e.is_dir and not e.size else core.fmt_size(e.size),
                      self.f_col, sub, right=True)
        if "kind" in cols:
            x, cw = cols["kind"]
            draw_text(p, QRectF(r.x() + x, cy, cw, ch), core.KIND_NAMES[kind], self.f_col, sub)
        p.restore()


class GridDelegate(QStyledItemDelegate):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.f = ui_font(13)

    def sizeHint(self, option, index):
        return QSize(112, 108)

    def paint(self, p, option, index):
        w = self.win
        e = w.model.entries[index.row()]
        sel = bool(option.state & QStyle.State_Selected)
        r = QRectF(option.rect).adjusted(4, 2, -4, -2)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        on_accent = sel and w.isActiveWindow()
        if sel or option.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T["accent_fill"] if on_accent else T["fill"]) if sel else QColor(T["hover"]))
            p.drawRoundedRect(r, 10, 10)
        kind = core.kind_of(e.ext, e.is_dir)
        dpr = p.device().devicePixelRatioF()
        p.drawPixmap(QPointF(r.center().x() - 24, r.y() + 10), tile_pixmap(kind, 48, on_accent, dpr))
        fm = QFontMetrics(self.f)
        text = fm.elidedText(e.name, Qt.ElideMiddle, int(r.width()) - 8)
        p.setFont(self.f)
        p.setPen(QColor("#FFFFFF" if on_accent else T["label"]))
        p.drawText(QRectF(r.x() + 4, r.y() + 64, r.width() - 8, 34),
                   Qt.AlignHCenter | Qt.AlignTop, text)
        p.restore()


class SmoothList(QListView):
    """QListView with eased mouse-wheel scrolling."""

    def __init__(self):
        super().__init__()
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.verticalScrollBar().setSingleStep(24)
        self._target = 0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(
            lambda v: self.verticalScrollBar().setValue(int(v)))

    def wheelEvent(self, e):
        if not e.pixelDelta().isNull() or e.modifiers() & Qt.ControlModifier:
            return super().wheelEvent(e)
        bar = self.verticalScrollBar()
        running = self._anim.state() == QVariantAnimation.Running
        base = self._target if running else bar.value()
        self._target = max(bar.minimum(), min(bar.maximum(), base - e.angleDelta().y() * .9))
        self._anim.stop()
        self._anim.setStartValue(bar.value())
        self._anim.setEndValue(self._target)
        self._anim.start()
        e.accept()


class Segmented(QWidget):
    """Apple-style segmented control with a sliding thumb."""
    changed = Signal(str)

    def __init__(self, items, seg_w=82):
        super().__init__()
        self.items, self.idx, self._pos, self.seg_w = items, 0, 0.0, seg_w
        self.setFixedHeight(30)
        self.setFixedWidth(seg_w * len(items) + 4)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(280)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.font_ = ui_font(13, 500)

    def _on_anim(self, v):
        self._pos = v
        self.update()

    def key(self):
        return self.items[self.idx][0]

    def set_key(self, key, animate=True, emit=False):
        i = next((n for n, (k, _) in enumerate(self.items) if k == key), 0)
        if i == self.idx:
            return
        self.idx = i
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(float(i))
            self._anim.start()
        else:
            self._pos = float(i)
            self.update()
        if emit:
            self.changed.emit(key)

    def mousePressEvent(self, e):
        i = int((e.position().x() - 2) // self.seg_w)
        i = max(0, min(len(self.items) - 1, i))
        self.set_key(self.items[i][0], emit=True)

    def keyPressEvent(self, e):
        d = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(e.key())
        if d:
            i = max(0, min(len(self.items) - 1, self.idx + d))
            self.set_key(self.items[i][0], emit=True)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T["seg"]))
        p.drawRoundedRect(QRectF(self.rect()), 9, 9)
        thumb = QRectF(2 + self._pos * self.seg_w, 2, self.seg_w, self.height() - 4)
        p.setBrush(QColor(0, 0, 0, 22))
        p.drawRoundedRect(thumb.translated(0, 1), 7, 7)
        p.setBrush(QColor(T["segsel"]))
        p.drawRoundedRect(thumb, 7, 7)
        p.setFont(self.font_)
        p.setPen(QColor(T["label"]))
        for n, (_, label) in enumerate(self.items):
            p.drawText(QRectF(2 + n * self.seg_w, 0, self.seg_w, self.height()),
                       Qt.AlignCenter, label)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(T["accent"]), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 9)


class PreviewWidget(QWidget):
    """Inspector preview: real image/text when available, else a drawn card."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(190)
        self.pm = None
        self.text = ""
        self.kind = 7
        self.name = ""

    def show_entry(self, kind, name, pm=None, text=""):
        self.kind, self.name, self.pm, self.text = kind, name, pm, text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.setClipPath(path)
        h = abs(hash(self.name)) % 360
        if self.pm is not None:
            p.fillRect(r, QColor(T["bg2"]))
            pm = self.pm.scaled(int(r.width()) * 2, int(r.height()) * 2,
                                Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(2)
            p.drawPixmap(QPointF((r.width() - pm.width() / 2) / 2,
                                 (r.height() - pm.height() / 2) / 2), pm)
        elif self.text:
            p.fillRect(r, QColor(T["bg2"]))
            p.setPen(QColor(T["label2"]))
            p.setFont(ui_font(12))
            p.drawText(r.adjusted(12, 10, -12, -10),
                       Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, self.text)
        elif self.kind == 2:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor.fromHsl(h, 190, 175))
            g.setColorAt(1, QColor.fromHsl((h + 45) % 360, 180, 135))
            p.fillRect(r, g)
        elif self.kind == 3:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor("#2B2D42"))
            g.setColorAt(1, QColor("#0F1020"))
            p.fillRect(r, g)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 50))
            p.drawEllipse(r.center(), 24, 24)
            p.drawPixmap(QPointF(r.center().x() - 10, r.center().y() - 10),
                         icon_pixmap("play", 22, "#FFFFFF", self.devicePixelRatioF()))
        elif self.kind == 1:
            p.fillRect(r, QColor(T["bg2"]))
            pw, ph = r.height() * .62, r.height() * .82
            page = QRectF(r.center().x() - pw / 2, r.center().y() - ph / 2, pw, ph)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 30))
            p.drawRoundedRect(page.translated(0, 2), 4, 4)
            p.setBrush(QColor("#FFFFFF"))
            p.drawRoundedRect(page, 4, 4)
            p.setBrush(QColor(T["accent_fill"]))
            p.drawRoundedRect(QRectF(page.x() + 9, page.y() + 12, pw * .5, 5), 2, 2)
            p.setBrush(QColor("#D6D6DC"))
            for i in range(7):
                ww = (pw - 18) * (.55 + ((h >> i) % 5) * .11)
                p.drawRoundedRect(QRectF(page.x() + 9, page.y() + 28 + i * 12, ww, 3), 1.5, 1.5)
        else:
            p.fillRect(r, QColor(T["bg2"]))
            dpr = self.devicePixelRatioF()
            p.drawPixmap(QPointF(r.center().x() - 32, r.center().y() - 32),
                         tile_pixmap(self.kind, 64, False, dpr))


class SearchField(QFrame):
    """Toolbar search: grows on focus, shows the real search time."""

    def __init__(self):
        super().__init__()
        self.setObjectName("searchField")
        self.setFixedHeight(32)
        self.w0, self.w1 = 290, 420
        self.setFixedWidth(self.w0)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(9, 0, 7, 0)
        lay.setSpacing(6)
        self.icon = QLabel()
        lay.addWidget(self.icon)
        self.edit = QLineEdit()
        self.edit.setObjectName("searchEdit")
        self.edit.setPlaceholderText("সার্চ করুন, লিখতেই রেজাল্ট")
        lay.addWidget(self.edit, 1)
        self.badge = QLabel("")
        self.badge.setObjectName("badge")
        lay.addWidget(self.badge)
        self.kbd = QLabel("Ctrl K")
        self.kbd.setObjectName("kbd")
        lay.addWidget(self.kbd)
        self.clear = QToolButton()
        self.clear.setObjectName("clearBtn")
        self.clear.setCursor(Qt.PointingHandCursor)
        self.clear.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.clear)
        self.clear.hide()
        self.badge.hide()
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(240)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(lambda v: self.setFixedWidth(int(v)))
        self.edit.installEventFilter(self)
        self.retheme()

    def retheme(self):
        self.icon.setPixmap(icon_pixmap("search", 16, T["label2"], 2.0))
        self.clear.setIcon(qicon("x", 10, T["bg"]))

    def set_has_text(self, has):
        self.kbd.setVisible(not has)
        self.clear.setVisible(has)
        self.badge.setVisible(has)

    def _grow(self, to):
        self.anim.stop()
        self.anim.setStartValue(self.width())
        self.anim.setEndValue(to)
        self.anim.start()

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() in (QEvent.FocusIn, QEvent.FocusOut):
            focus = ev.type() == QEvent.FocusIn
            self.setProperty("focused", focus)
            self.style().unpolish(self)
            self.style().polish(self)
            self._grow(self.w1 if focus else self.w0)
        return super().eventFilter(obj, ev)


class Crumbs(QWidget):
    navigate = Signal(object)

    def __init__(self):
        super().__init__()
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_parts(self, parts, title=None):
        while self.lay.count():
            it = self.lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if title:
            lab = QLabel(title)
            lab.setObjectName("cur")
            self.lay.addWidget(lab)
        else:
            for n, (text, loc) in enumerate(parts):
                last = n == len(parts) - 1
                if last:
                    lab = QLabel(text)
                    lab.setObjectName("cur")
                    self.lay.addWidget(lab)
                else:
                    b = QPushButton(text)
                    b.setObjectName("crumb")
                    b.setCursor(Qt.PointingHandCursor)
                    if loc is None:
                        b.setEnabled(False)
                    else:
                        b.clicked.connect(lambda _=False, l=loc: self.navigate.emit(l))
                    self.lay.addWidget(b)
                    sep = QLabel()
                    sep.setPixmap(icon_pixmap("right", 12, T["label3"], 2.0))
                    self.lay.addWidget(sep)
        self.lay.addStretch(1)


# ------------------------------------------------------------------ workers
class IndexWorker(QThread):
    progress = Signal(int, float, str)
    finished_all = Signal(int)

    def __init__(self, db_path, roots, force=False):
        super().__init__()
        self.db_path, self.roots, self.force = db_path, roots, force
        self.stop_flag = threading.Event()

    def run(self):
        db = core.IndexDB(self.db_path)
        for root in self.roots:
            if self.stop_flag.is_set():
                break
            age = time.time() - db.root_done_at(root)
            if not self.force and age < 6 * 3600 and db.count() > 0:
                continue                      # fresh enough; cache serves search
            db.scan_root(root,
                         progress=lambda n, s, r=root: self.progress.emit(n, s, r),
                         stop=self.stop_flag)
        total = db.count()
        db.close()
        self.finished_all.emit(total)


class MemLoader(QThread):
    done = Signal(int)

    def __init__(self, mem, db_path):
        super().__init__()
        self.mem, self.db_path = mem, db_path

    def run(self):
        try:
            self.mem.load_db(self.db_path)
        except Exception:
            pass
        self.done.emit(self.mem.count())


# ------------------------------------------------------------------- window
class ManagerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(core.APP_NAME)
        self.resize(1360, 860)
        self.setMinimumSize(760, 520)
        self.setAcceptDrops(True)

        self.home = os.path.abspath(os.environ.get("FMQT_HOME") or os.path.expanduser("~"))
        self.db = core.IndexDB()
        self.mem = core.MemIndex()
        self.tabs = []
        self.active_tab = 0
        self.entries = []
        self.view_mode = "list"
        self.sort_key, self.sort_rev = None, False
        self.undo_stack = []
        self.zip_browse = None
        self.search_filter = "all"
        self.searching = False
        self._search_pending = False
        self._saved = None
        self._pending_select = None
        self.two_line = False
        self.row_h = 36
        self.mem_loader = None
        self.mem_dirty = False
        self.model = EntryModel(self)

        self._build_ui()
        self.new_tab(("folder", self.home))
        self._start_indexing()
        self._start_watcher()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.side = self._sidebar()
        h.addWidget(self.side)
        main = QWidget()
        main.setObjectName("main")
        v = QVBoxLayout(main)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._toolbar())
        self.tabbar = QFrame()
        self.tabbar.setObjectName("tabbar")
        self.tab_row = QHBoxLayout(self.tabbar)
        self.tab_row.setContentsMargins(12, 6, 12, 2)
        self.tab_row.setSpacing(4)
        v.addWidget(self.tabbar)
        v.addWidget(self._strip())
        v.addWidget(self._list_area(), 1)
        v.addWidget(self._status_bar())
        h.addWidget(main, 1)
        self.insp = self._inspector()
        h.addWidget(self.insp)
        self._fit_panels()

    def _ibtn(self, icon, tip, fn, checkable=False):
        b = QToolButton()
        b.setObjectName("ib")
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.setCheckable(checkable)
        b.setFocusPolicy(Qt.NoFocus)
        b.setProperty("icon_name", icon)
        b.clicked.connect(fn)
        self._ibuttons.append(b)
        return b

    def _toolbar(self):
        self._ibuttons = []
        bar = QFrame()
        bar.setObjectName("toolbar")
        bar.setFixedHeight(52)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(6)
        self.b_side = self._ibtn("sidebar", "সাইডবার", self.toggle_side, True)
        self.b_side.setChecked(True)
        self.b_back = self._ibtn("left", "পিছনে (Alt+←)", self.go_back)
        self.b_fwd = self._ibtn("right", "সামনে (Alt+→)", self.go_forward)
        self.b_up = self._ibtn("up", "উপরে (Backspace)", self.go_up)
        for b in (self.b_side, self.b_back, self.b_fwd, self.b_up):
            lay.addWidget(b)
        lay.addSpacing(8)
        self.crumbs = Crumbs()
        self.crumbs.navigate.connect(self.navigate)
        lay.addWidget(self.crumbs, 1)
        self.search = SearchField()
        self.search_box = self.search.edit
        self.search_box.textChanged.connect(self._on_search_text)
        self.search_box.installEventFilter(self)
        self.search.clear.clicked.connect(lambda: (self.search_box.clear(), self.search_box.setFocus()))
        self.search.kbd.setText("⌘ K" if sys.platform == "darwin" else "Ctrl K")
        lay.addWidget(self.search)
        self.b_tab = self._ibtn("plus", "নতুন ট্যাব (Ctrl+T)",
                                lambda: self.new_tab(self.tabs[self.active_tab]["loc"]))
        self.b_insp = self._ibtn("info", "ইনস্পেক্টর", self.toggle_insp, True)
        self.b_insp.setChecked(True)
        lay.addWidget(self.b_tab)
        lay.addWidget(self.b_insp)
        self._refresh_ibuttons()
        return bar

    def _refresh_ibuttons(self):
        for b in self._ibuttons:
            color = T["accent_text"] if b.isCheckable() and b.isChecked() else T["label2"]
            if not b.isEnabled():
                color = T["label3"]
            b.setIcon(qicon(b.property("icon_name"), 18, color))

    def _strip(self):
        """Actions row normally; file-type filter while searching."""
        self.strip = QStackedWidget()
        self.strip.setObjectName("strip")
        self.strip.setFixedHeight(46)
        acts = QWidget()
        al = QHBoxLayout(acts)
        al.setContentsMargins(10, 8, 14, 6)
        al.setSpacing(2)
        for text, fn, primary in (
                ("নতুন ফোল্ডার", self.new_folder, True),
                ("কপি", lambda: self.clipboard_op(cut=False), False),
                ("পেস্ট", self.paste, False),
                ("ZIP করুন", self.zip_selected, False),
                ("রিনেম", self.rename_selected, False)):
            b = QPushButton(text)
            b.setObjectName("pri" if primary else "tool")
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(fn)
            if primary:
                b.setMinimumHeight(28)
                al.addWidget(b)
                al.addSpacing(6)
            else:
                al.addWidget(b)
        al.addStretch(1)
        self.view_seg = Segmented([("list", "লিস্ট"), ("grid", "গ্রিড")], 64)
        self.view_seg.changed.connect(self._set_view)
        al.addWidget(self.view_seg)
        self.strip.addWidget(acts)

        flt = QWidget()
        fl = QHBoxLayout(flt)
        fl.setContentsMargins(16, 8, 16, 6)
        fl.setSpacing(14)
        self.filter_seg = Segmented([("all", "সব"), ("doc", "ডকুমেন্ট"), ("image", "ছবি"),
                                     ("video", "ভিডিও"), ("today", "আজকের")], 82)
        self.filter_seg.changed.connect(self._set_filter)
        fl.addWidget(self.filter_seg)
        self.sum_label = QLabel("")
        self.sum_label.setObjectName("sum")
        fl.addWidget(self.sum_label, 1)
        self.strip.addWidget(flt)
        return self.strip

    def _list_area(self):
        area = QFrame()
        area.setObjectName("listArea")
        lay = QVBoxLayout(area)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.headbar = QFrame()
        self.headbar.setObjectName("headbar")
        self.headbar.setFixedHeight(32)
        self.hbtns = {}
        for key, text in (("name", "নাম"), ("date", "তারিখ"), ("size", "সাইজ"), ("kind", "টাইপ")):
            b = QPushButton(text, self.headbar)
            b.setObjectName("hb")
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, k=key: self._sort_by(k))
            self.hbtns[key] = b
        self.headbar.resizeEvent = lambda e: self._place_header()
        lay.addWidget(self.headbar)

        stack = QWidget()
        sl = QVBoxLayout(stack)
        sl.setContentsMargins(0, 0, 0, 0)
        self.view = SmoothList()
        self.view.setModel(self.model)
        self.view.setUniformItemSizes(True)
        self.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.view.setDragEnabled(True)
        self.view.setItemDelegate(RowDelegate(self))
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._context_menu)
        self.view.activated.connect(lambda idx: self._activate_row(idx.row()))
        sl.addWidget(self.view)
        self.grid = SmoothList()
        self.grid.setModel(self.model)
        self.grid.setSelectionModel(self.view.selectionModel())
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setGridSize(QSize(112, 108))
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setDragEnabled(True)
        self.grid.setItemDelegate(GridDelegate(self))
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._context_menu)
        self.grid.activated.connect(lambda idx: self._activate_row(idx.row()))
        self.grid.hide()
        sl.addWidget(self.grid)
        self.view.selectionModel().selectionChanged.connect(lambda *_: self._on_selection())
        lay.addWidget(stack, 1)

        self.empty = QFrame(stack)
        self.empty.setObjectName("listArea")
        el = QVBoxLayout(self.empty)
        el.setAlignment(Qt.AlignCenter)
        self.empty_icon = QLabel()
        self.empty_icon.setAlignment(Qt.AlignCenter)
        self.empty_title = QLabel("")
        self.empty_title.setObjectName("emptyTitle")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_sub = QLabel("")
        self.empty_sub.setObjectName("muted")
        self.empty_sub.setAlignment(Qt.AlignCenter)
        self.empty_btn = QPushButton("ফিল্টার সরান")
        self.empty_btn.setObjectName("sec")
        self.empty_btn.clicked.connect(lambda: self.filter_seg.set_key("all", emit=True))
        for wdg in (self.empty_icon, self.empty_title, self.empty_sub):
            el.addWidget(wdg)
        el.addWidget(self.empty_btn, 0, Qt.AlignHCenter)
        self.empty.hide()
        self._stack = stack
        stack.resizeEvent = lambda e: self.empty.setGeometry(stack.rect())
        return area

    def _place_header(self):
        w = self.headbar.width()
        name_x, name_w, cols = col_layout(w - 16)
        self.hbtns["name"].setGeometry(8 + name_x, 0, name_w, 32)
        for key in ("date", "size", "kind"):
            b = self.hbtns[key]
            b.setVisible(key in cols)
            if key in cols:
                x, cw = cols[key]
                b.setGeometry(8 + x, 0, cw, 32)
        self.hbtns["size"].setStyleSheet("text-align: right;")
        self._style_header()

    def _style_header(self):
        names = {"name": "নাম", "date": "তারিখ", "size": "সাইজ", "kind": "টাইপ"}
        for key, b in self.hbtns.items():
            on = key == self.sort_key
            b.setProperty("on", on)
            b.setText(names[key] + (("  ↑" if not self.sort_rev else "  ↓") if on else ""))
            b.style().unpolish(b)
            b.style().polish(b)

    def _inspector(self):
        insp = QFrame()
        insp.setObjectName("inspector")
        insp.setFixedWidth(296)
        outer = QVBoxLayout(insp)
        outer.setContentsMargins(0, 0, 0, 0)
        self.insp_stack = QStackedWidget()
        outer.addWidget(self.insp_stack)

        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setContentsMargins(20, 40, 20, 20)
        t = QLabel("কিছু নির্বাচন করুন")
        t.setObjectName("muted")
        t.setAlignment(Qt.AlignCenter)
        hint = QLabel("ফাইলের প্রিভিউ আর তথ্য এখানে দেখাবে।\nসার্চ করতে Ctrl+K চাপুন।")
        hint.setObjectName("muted")
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        el.addWidget(t)
        el.addWidget(hint)
        el.addStretch(1)
        self.insp_stack.addWidget(empty)

        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(20, 20, 20, 16)
        pl.setSpacing(6)
        self.preview = PreviewWidget()
        pl.addWidget(self.preview)
        pl.addSpacing(8)
        self.preview_name = QLabel("")
        self.preview_name.setObjectName("h3")
        self.preview_name.setWordWrap(True)
        self.preview_name.setTextInteractionFlags(Qt.TextSelectableByMouse)
        pl.addWidget(self.preview_name)
        self.preview_sub = QLabel("")
        self.preview_sub.setObjectName("muted")
        pl.addWidget(self.preview_sub)
        pl.addSpacing(8)
        self.preview_details = QLabel("")
        self.preview_details.setWordWrap(True)
        self.preview_details.setTextFormat(Qt.RichText)
        pl.addWidget(self.preview_details)
        pl.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(8)
        b = QPushButton("খুলুন")
        b.setObjectName("pri")
        b.clicked.connect(self.open_selected)
        row.addWidget(b)
        b2 = QPushButton("ফোল্ডারে দেখান")
        b2.setObjectName("sec")
        b2.clicked.connect(self.show_in_folder)
        row.addWidget(b2)
        row.addStretch(1)
        pl.addLayout(row)
        dele = QPushButton("Recycle Bin-এ পাঠান")
        dele.setObjectName("danger")
        dele.clicked.connect(self.delete_selected)
        pl.addWidget(dele, 0, Qt.AlignLeft)
        self.insp_stack.addWidget(page)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(110)
        self._preview_timer.timeout.connect(self._heavy_preview)
        return insp

    def _status_bar(self):
        bar = QFrame()
        bar.setObjectName("status")
        bar.setFixedHeight(28)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(7)
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color:#F5A623;font-size:10px;")
        lay.addWidget(self.status_dot)
        self.status_text = QLabel("ইনডেক্স লোড হচ্ছে…")
        self.status_text.setObjectName("statusText")
        lay.addWidget(self.status_text)
        self.index_bar = QProgressBar()
        self.index_bar.setRange(0, 0)
        self.index_bar.setTextVisible(False)
        self.index_bar.setFixedWidth(160)
        self.index_bar.hide()
        lay.addWidget(self.index_bar)
        lay.addStretch(1)
        self.selection_text = QLabel("")
        self.selection_text.setObjectName("statusRight")
        lay.addWidget(self.selection_text)
        return bar

    def _side_item(self, layout, icon, text, fn, key=None):
        b = QPushButton(text)
        b.setObjectName("side")
        b.setCursor(Qt.PointingHandCursor)
        b.setIcon(qicon(icon, 16, T["accent_text"]))
        b.setIconSize(QSize(16, 16))
        b.setProperty("icon_name", icon)
        b.setStyleSheet("")
        b.clicked.connect(fn)
        layout.addWidget(b)
        self._side_all.append(b)
        if key is not None:
            self.side_buttons[key] = b
        return b

    def _sidebar(self):
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(248)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("sideInner")
        inner.setMinimumWidth(248)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(10, 14, 10, 12)
        lay.setSpacing(2)
        self._side_all = []
        self.side_buttons = {}

        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 12)
        logo = QLabel("ফা")
        logo.setFixedSize(30, 30)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet("background:#0071EC;color:white;border-radius:9px;"
                           "font-size:15px;font-weight:600;")
        brand.addWidget(logo)
        title = QLabel(core.APP_NAME)
        title.setStyleSheet("font-size:15px;font-weight:600;")
        brand.addWidget(title)
        brand.addStretch(1)
        lay.addLayout(brand)

        def section(t):
            lab = QLabel(t)
            lab.setObjectName("section")
            lab.setContentsMargins(10, 12, 0, 3)
            lay.addWidget(lab)

        section("দ্রুত অ্যাক্সেস")
        quick = [("home", "হোম", self.home),
                 ("download", "Downloads", os.path.join(self.home, "Downloads")),
                 ("desktop", "Desktop", os.path.join(self.home, "Desktop")),
                 ("doc", "Documents", os.path.join(self.home, "Documents")),
                 ("image", "ছবি", os.path.join(self.home, "Pictures"))]
        for icon, name, path in quick:
            self._side_item(lay, icon, name,
                            lambda _=False, p=path: self.navigate(("folder", p)), key=path)
        section("পছন্দের ফোল্ডার")
        self.fav_layout = QVBoxLayout()
        self.fav_layout.setSpacing(2)
        lay.addLayout(self.fav_layout)
        self._side_item(lay, "plus", "এই ফোল্ডার যোগ করুন", self._add_favorite)
        self._load_favorites()

        section("ড্রাইভ")
        for drive in core.fixed_drives():
            used, total = core.drive_usage(drive)
            label = drive.rstrip("\\/")
            if os.name == "nt":
                try:
                    import ctypes
                    buf = ctypes.create_unicode_buffer(64)
                    ctypes.windll.kernel32.GetVolumeInformationW(
                        drive, buf, 64, None, None, None, None, 0)
                    if buf.value:
                        label = f"{drive[:2]} {buf.value}"
                except Exception:
                    pass
            self._side_item(lay, "disk", label or drive,
                            lambda _=False, p=drive: self.navigate(("folder", p)))
            info = QLabel(f"{core.fmt_size(used)} / {core.fmt_size(total)}")
            info.setObjectName("muted")
            info.setStyleSheet("font-size:12px;")
            info.setContentsMargins(36, 0, 0, 0)
            lay.addWidget(info)
            bar = QProgressBar()
            bar.setRange(0, 100)
            frac = int(used * 100 / total) if total else 0
            bar.setValue(frac)
            bar.setTextVisible(False)
            if frac > 85:
                bar.setStyleSheet("QProgressBar::chunk{background:#D70015;}")
            wrap = QHBoxLayout()
            wrap.setContentsMargins(36, 2, 10, 4)
            wrap.addWidget(bar)
            lay.addLayout(wrap)

        section("স্মার্ট টুলস")
        self._side_item(lay, "dup", "ডুপ্লিকেট ফাইল", lambda: self.smart_view("dup"))
        self._side_item(lay, "clock", "পুরনো ফাইল", lambda: self.smart_view("old"))
        self._side_item(lay, "disk", "বড় ফাইল", lambda: self.smart_view("big"))
        self._side_item(lay, "wand", "অর্গানাইজ করুন", self.organize_current)
        self._side_item(lay, "star", "ডিস্ক অ্যানালাইসিস", lambda: self.smart_view("disk"))
        self._side_item(lay, "report", "ফাইল রিপোর্ট (HTML)", self.html_report)

        lay.addStretch(1)
        credit = QLabel(f"ডেভেলপার: {core.DEVELOPER.split(' /')[0]}")
        credit.setObjectName("muted")
        credit.setStyleSheet("font-size:12px;")
        credit.setContentsMargins(10, 10, 0, 0)
        lay.addWidget(credit)
        scroll.setWidget(inner)
        wrap = QVBoxLayout(side)
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.addWidget(scroll)
        return side

    # ------------------------------------------------------ panels + theme
    def _animate_width(self, widget, target):
        anim = getattr(widget, "_wanim", None)
        if anim is None:
            anim = widget._wanim = QVariantAnimation(widget)
            anim.setDuration(300)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.valueChanged.connect(lambda v, w=widget: w.setFixedWidth(int(v)))
        anim.stop()
        anim.setStartValue(widget.width())
        anim.setEndValue(target)
        anim.start()

    def toggle_side(self):
        self._animate_width(self.side, 248 if self.b_side.isChecked() else 0)
        self._refresh_ibuttons()

    def toggle_insp(self):
        self._animate_width(self.insp, 296 if self.b_insp.isChecked() else 0)
        self._refresh_ibuttons()

    def _fit_panels(self):
        w = self.width()
        if w < 1180 and self.b_insp.isChecked():
            self.b_insp.setChecked(False)
            self.insp.setFixedWidth(0)
        if w < 860 and self.b_side.isChecked():
            self.b_side.setChecked(False)
            self.side.setFixedWidth(0)
        self._refresh_ibuttons()

    def retheme(self):
        """Called after the system switches light/dark."""
        self._refresh_ibuttons()
        self.search.retheme()
        for b in self._side_all:
            b.setIcon(qicon(b.property("icon_name"), 16, T["accent_text"]))
        self._update_chrome()
        self.view.viewport().update()
        self.grid.viewport().update()
        self.view_seg.update()
        self.filter_seg.update()

    # ------------------------------------------------------------- tabs/nav
    def new_tab(self, loc):
        self.tabs.append({"loc": loc, "back": [], "fwd": []})
        self.active_tab = len(self.tabs) - 1
        self._render_tabs()
        self._load_loc()

    def _render_tabs(self):
        while self.tab_row.count():
            item = self.tab_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.tabbar.setVisible(len(self.tabs) > 1)
        for i, tab in enumerate(self.tabs):
            b = QPushButton(self._loc_name(tab["loc"]) + ("   ×" if i == self.active_tab else ""))
            b.setObjectName("tab")
            b.setProperty("active", i == self.active_tab)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, i=i: self._tab_click(i))
            self.tab_row.addWidget(b)
        self.tab_row.addStretch(1)

    def _tab_click(self, i):
        if i == self.active_tab and len(self.tabs) > 1:
            pos = self.tabbar.mapFromGlobal(self.cursor().pos())
            btn = self.tab_row.itemAt(i).widget()
            if pos.x() > btn.geometry().right() - 26:
                self.close_tab()
                return
        self.active_tab = i
        self._render_tabs()
        self._load_loc()

    def close_tab(self):
        if len(self.tabs) > 1:
            del self.tabs[self.active_tab]
            self.active_tab = max(0, self.active_tab - 1)
            self._render_tabs()
            self._load_loc()

    def _loc_name(self, loc):
        kind = loc[0]
        if kind == "folder":
            return os.path.basename(loc[1].rstrip("\\/")) or loc[1]
        if kind == "zip":
            inner = loc[2].rstrip("/")
            return os.path.basename(inner) or os.path.basename(loc[1])
        return {"big": "বড় ফাইল", "old": "পুরনো ফাইল", "disk": "ডিস্ক অ্যানালাইসিস",
                "dup": "ডুপ্লিকেট ফাইল"}.get(loc[1], loc[1])

    def navigate(self, loc, push=True):
        if self.searching:
            self._clear_search(silent=True)
        tab = self.tabs[self.active_tab]
        if push and tab["loc"] != loc:
            tab["back"].append(tab["loc"])
            tab["fwd"].clear()
        tab["loc"] = loc
        self._render_tabs()
        self._load_loc()

    def go_back(self):
        tab = self.tabs[self.active_tab]
        if tab["back"]:
            if self.searching:
                self._clear_search(silent=True)
            tab["fwd"].append(tab["loc"])
            tab["loc"] = tab["back"].pop()
            self._render_tabs(); self._load_loc()

    def go_forward(self):
        tab = self.tabs[self.active_tab]
        if tab["fwd"]:
            if self.searching:
                self._clear_search(silent=True)
            tab["back"].append(tab["loc"])
            tab["loc"] = tab["fwd"].pop()
            self._render_tabs(); self._load_loc()

    def go_up(self):
        loc = self.tabs[self.active_tab]["loc"]
        if loc[0] == "folder":
            parent = os.path.dirname(loc[1].rstrip("\\/"))
            if parent and parent != loc[1]:
                self.navigate(("folder", parent))
        elif loc[0] == "zip":
            inner = loc[2].rstrip("/")
            if "/" in inner:
                self.navigate(("zip", loc[1], inner.rsplit("/", 1)[0] + "/"))
            elif inner:
                self.navigate(("zip", loc[1], ""))
            else:
                self.navigate(("folder", os.path.dirname(loc[1])))

    def _folder_parts(self, path):
        path = os.path.normpath(path)
        home = os.path.normpath(self.home)
        parts = []
        if path == home or path.startswith(home + os.sep):
            parts.append(("হোম", ("folder", home)))
            rel = os.path.relpath(path, home)
            cur = home
            if rel != ".":
                for seg in rel.split(os.sep):
                    cur = os.path.join(cur, seg)
                    parts.append((seg, ("folder", cur)))
        else:
            drive, tail = os.path.splitdrive(path)
            cur = (drive + os.sep) if drive else os.sep
            parts.append((drive or os.sep, ("folder", cur)))
            for seg in [s for s in tail.split(os.sep) if s]:
                cur = os.path.join(cur, seg)
                parts.append((seg, ("folder", cur)))
        if len(parts) > 4:
            parts = [parts[0], ("…", None)] + parts[-3:]
        return parts

    def _update_chrome(self):
        loc = self.tabs[self.active_tab]["loc"]
        if self.searching:
            self.crumbs.set_parts([], title="সার্চ ফলাফল")
        elif loc[0] == "folder":
            self.crumbs.set_parts(self._folder_parts(loc[1]))
        elif loc[0] == "zip":
            parts = [(os.path.basename(loc[1]), ("zip", loc[1], ""))]
            acc = ""
            for seg in [s for s in loc[2].split("/") if s]:
                acc += seg + "/"
                parts.append((seg, ("zip", loc[1], acc)))
            self.crumbs.set_parts(parts)
        else:
            self.crumbs.set_parts([], title={
                "big": "বড় ফাইল (সবচেয়ে বড় আগে)", "old": "১৮০ দিনের বেশি পুরনো",
                "disk": "ডিস্ক অ্যানালাইসিস (বড় ফোল্ডার)", "dup": "ডুপ্লিকেট ফাইল"}[loc[1]])
        tab = self.tabs[self.active_tab]
        self.b_back.setEnabled(bool(tab["back"]))
        self.b_fwd.setEnabled(bool(tab["fwd"]))
        self._refresh_ibuttons()
        for path, btn in self.side_buttons.items():
            btn.setProperty("active", loc[0] == "folder" and not self.searching
                            and os.path.normpath(loc[1]) == os.path.normpath(path))
            btn.style().unpolish(btn); btn.style().polish(btn)
        for k, b in self.hbtns.items():
            pass

    def _load_loc(self):
        loc = self.tabs[self.active_tab]["loc"]
        self.zip_browse = None
        if loc[0] == "folder":
            self.entries = self._read_folder(loc[1])
        elif loc[0] == "zip":
            self.zip_browse = core.ZipBrowse(loc[1])
            self.entries = self.zip_browse.children(loc[2])
        elif loc[0] == "smart":
            kind = loc[1]
            if kind == "big":
                self.entries = self.db.largest()
            elif kind == "old":
                self.entries = self.db.oldest()
            elif kind == "disk":
                self.entries = self.db.largest_folders()
            else:
                self.entries = list(getattr(self, "dup_entries", []))
        self._sort_entries()
        self._apply_entries(two=loc[0] == "smart")
        self._update_chrome()
        if self._pending_select:
            path, self._pending_select = self._pending_select, None
            for r, e in enumerate(self.entries):
                if e.path == path:
                    idx = self.model.index(r)
                    self.view.setCurrentIndex(idx)
                    self.view.scrollTo(idx, QAbstractItemView.PositionAtCenter)
                    break

    def _read_folder(self, folder):
        out = []
        try:
            with os.scandir(folder) as it:
                for e in it:
                    try:
                        is_dir = e.is_dir(follow_symlinks=False)
                        st = e.stat(follow_symlinks=False)
                        out.append(Entry(e.path, e.name,
                                         0 if is_dir else st.st_size,
                                         st.st_mtime, is_dir))
                    except OSError:
                        continue
        except OSError:
            pass
        return out

    def _sort_by(self, key):
        keys = {"name": "name", "date": "mtime", "size": "size", "kind": "type"}
        k = keys[key]
        if self.sort_key == k:
            self.sort_rev = not self.sort_rev
        else:
            self.sort_key, self.sort_rev = k, key in ("date", "size")
        self._sort_entries()
        self._apply_entries(two=self.two_line, keep_selection=True)

    def _sort_entries(self):
        browsing = not self.searching and \
            self.tabs[self.active_tab]["loc"][0] in ("folder", "zip")
        if isinstance(self.entries, core.LazyEntries):
            if self.sort_key:
                self.entries = self.entries.sorted(self.sort_key, self.sort_rev)
            return
        key = self.sort_key or ("name" if browsing else None)
        if key is None:
            return
        fn = {"name": lambda e: e.name.lower(), "size": lambda e: e.size,
              "mtime": lambda e: e.mtime, "type": lambda e: e.ext}[key]
        self.entries.sort(key=fn, reverse=self.sort_rev)
        if browsing:
            self.entries.sort(key=lambda e: not e.is_dir)      # folders first

    def _type_label(self, e):
        if e.is_dir:
            return "ফোল্ডার"
        return core.EXT_CATEGORY.get(e.ext, e.ext[1:].upper() or "ফাইল")

    def _apply_entries(self, two=False, keep_selection=False, toks=()):
        keep = None
        if keep_selection:
            sel = self.selected_entries()
            keep = sel[0].path if sel else None
        self.two_line = two
        self.row_h = 52 if two else 36
        self.model.set_entries(self.entries, toks)
        self.view.scrollToTop()
        self.empty.setVisible(len(self.entries) == 0)
        if len(self.entries) == 0:
            self._fill_empty()
        self.selection_text.setText(f"{bn(len(self.entries))}টি আইটেম")
        self._style_header()
        self._show_inspector(None)
        if keep:
            for r, e in enumerate(self.entries):
                if e.path == keep:
                    self.view.setCurrentIndex(self.model.index(r))
                    break

    def _fill_empty(self):
        if self.searching:
            self.empty_icon.setPixmap(icon_pixmap("search", 34, T["label3"], 2.0))
            self.empty_title.setText(f"“{self.search_box.text().strip()}” এর জন্য কিছু মেলেনি")
            self.empty_sub.setText("অন্য বানান লিখে দেখুন।")
            self.empty_btn.setVisible(self.search_filter != "all")
        else:
            self.empty_icon.setPixmap(QPixmap())
            self.empty_title.setText("ফোল্ডারটি খালি")
            self.empty_sub.setText("এখানে কোনো ফাইল নেই।")
            self.empty_btn.hide()

    def _set_view(self, mode):
        self.view_mode = mode
        self.view.setVisible(mode == "list")
        self.grid.setVisible(mode == "grid")
        self.headbar.setVisible(mode == "list")
        (self.view if mode == "list" else self.grid).setFocus()

    # ------------------------------------------------------------ selection
    def selected_rows(self):
        return sorted({i.row() for i in self.view.selectionModel().selectedIndexes()})

    def selected_entries(self):
        n = len(self.entries)
        return [self.entries[r] for r in self.selected_rows() if r < n]

    def _on_selection(self):
        sel = self.selected_entries()
        if sel:
            total = sum(e.size for e in sel)
            self.selection_text.setText(
                f"{bn(len(sel))}টি নির্বাচিত · {core.fmt_size(total)}")
            self._show_inspector(sel[0])
        else:
            self.selection_text.setText(f"{bn(len(self.entries))}টি আইটেম")
            self._show_inspector(None)

    # --------------------------------------------------------------- preview
    def _show_inspector(self, entry):
        self._insp_entry = entry
        if entry is None:
            self.insp_stack.setCurrentIndex(0)
            return
        self.insp_stack.setCurrentIndex(1)
        loc = self.tabs[self.active_tab]["loc"]
        kind = core.kind_of(entry.ext, entry.is_dir)
        self.preview_name.setText(entry.name)
        self.preview_sub.setText(core.KIND_NAMES[kind] +
                                 ("" if entry.is_dir and not entry.size
                                  else " · " + core.fmt_size(entry.size)))
        where = (os.path.basename(loc[1]) if loc[0] == "zip"
                 else short_path(os.path.dirname(entry.path.rstrip("\\/")), self.home))
        rows = [("স্থান", where),
                ("পরিবর্তিত", core.fmt_date(entry.mtime))]
        self.preview_details.setText(self._details_html(rows))
        self.preview.show_entry(kind, entry.name)
        self._preview_timer.start()           # heavy part (file reads) is debounced

    def _details_html(self, rows):
        out = "<table cellspacing='6'>"
        for k, v in rows:
            out += (f"<tr><td style='color:{T['label2']};font-size:13px'>{k}</td>"
                    f"<td style='font-size:13px'>{v}</td></tr>")
        return out + "</table>"

    def _heavy_preview(self):
        entry = getattr(self, "_insp_entry", None)
        if entry is None:
            return
        loc = self.tabs[self.active_tab]["loc"]
        kind = core.kind_of(entry.ext, entry.is_dir)
        rows = [("স্থান", self.preview_details.text())]
        if not entry.is_dir and loc[0] != "zip" and not self.searching:
            dup = self.db.same_name_size_count(entry.name, entry.size, entry.path)
            if dup:
                where = (short_path(os.path.dirname(entry.path), self.home))
                self.preview_details.setText(self._details_html([
                    ("স্থান", where), ("পরিবর্তিত", core.fmt_date(entry.mtime)),
                    ("ডুপ্লিকেট", f"আরও {bn(dup)}টি কপি আছে")]))
        data = None
        if entry.ext in IMAGE_EXTS:
            try:
                if loc[0] == "zip" and self.zip_browse:
                    data = self.zip_browse.read(entry.path, 8 * 1024 * 1024)
                elif os.path.isfile(entry.path):
                    with open(entry.path, "rb") as fh:
                        data = fh.read(8 * 1024 * 1024)
            except OSError:
                data = None
        if data:
            pm = QPixmap()
            if pm.loadFromData(data):
                self.preview.show_entry(kind, entry.name, pm=pm)
                return
        if entry.ext in TEXT_EXTS:
            try:
                if loc[0] == "zip" and self.zip_browse:
                    text = self.zip_browse.read(entry.path, 4096).decode("utf-8", "replace")
                else:
                    with open(entry.path, encoding="utf-8", errors="replace") as fh:
                        text = fh.read(4096)
                self.preview.show_entry(kind, entry.name, text=text[:600])
            except OSError:
                pass

    # ------------------------------------------------------------------ open
    def _activate_row(self, row):
        if row < 0 or row >= len(self.entries):
            return
        if self.searching:
            e = self.entries[row]
            if e.is_dir:
                self._clear_search(silent=True)
                self.navigate(("folder", e.path))
            elif e.ext == ".zip":
                self._clear_search(silent=True)
                self.navigate(("zip", e.path, ""))
            else:
                self._pending_select = e.path
                self._clear_search(silent=True)
                self.navigate(("folder", os.path.dirname(e.path)))
            return
        self.open_entry(row)

    def open_entry(self, row):
        if row >= len(self.entries):
            return
        e = self.entries[row]
        loc = self.tabs[self.active_tab]["loc"]
        if loc[0] == "zip":
            if e.is_dir:
                self.navigate(("zip", loc[1], e.path))
            else:
                self._show_inspector(e)
            return
        if e.is_dir:
            self.navigate(("folder", e.path))
        elif e.ext == ".zip":
            self.navigate(("zip", e.path, ""))     # browse inside, never external
        else:
            self._open_external(e.path)

    def open_selected(self):
        rows = self.selected_rows()
        if rows:
            self._activate_row(rows[0])

    def _open_external(self, path):
        try:
            if os.name == "nt":
                os.startfile(path)  # noqa
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except OSError as exc:
            QMessageBox.warning(self, core.APP_NAME, f"খোলা যায়নি:\n{exc}")

    def show_in_folder(self):
        sel = self.selected_entries()
        if not sel:
            return
        path = sel[0].path
        if os.name == "nt" and not self.searching:
            subprocess.Popen(["explorer", "/select,", path])
        else:
            self._pending_select = path
            self._clear_search(silent=True)
            self.navigate(("folder", os.path.dirname(path)))

    # ------------------------------------------------------------------- ops
    def _current_folder(self):
        loc = self.tabs[self.active_tab]["loc"]
        return loc[1] if loc[0] == "folder" and not self.searching else None

    def _confirm(self, title, text):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.setDefaultButton(QMessageBox.No)
        box.button(QMessageBox.Yes).setText("হ্যাঁ, নিশ্চিত")
        box.button(QMessageBox.No).setText("না")
        return box.exec() == QMessageBox.Yes

    def delete_selected(self):
        sel = [e for e in self.selected_entries()
               if self.tabs[self.active_tab]["loc"][0] != "zip"]
        if not sel:
            return
        total = sum(e.size for e in sel)
        preview = "\n".join(e.path for e in sel[:10])
        if len(sel) > 10:
            preview += f"\n…আরও {len(sel) - 10}টি"
        if not self._confirm(
                "Recycle Bin-এ পাঠান",
                f"{len(sel)}টি আইটেম ({core.fmt_size(total)}) Recycle Bin-এ "
                f"পাঠানো হবে।\nস্থায়ী ডিলিট নয় — ফেরত আনা যাবে।\n\n{preview}\n\nনিশ্চিত?"):
            return
        try:
            from send2trash import send2trash
        except ImportError:
            QMessageBox.warning(self, core.APP_NAME,
                                "Recycle Bin মডিউল পাওয়া যায়নি।")
            return
        failed = []
        for e in sel:
            try:
                send2trash(e.path)
            except Exception:
                failed.append(e.path)
        if failed:
            QMessageBox.warning(self, core.APP_NAME,
                                "পাঠানো যায়নি:\n" + "\n".join(failed[:10]))
        self._reload_current()

    def _reload_current(self):
        if self.searching:
            self._run_search()
        else:
            self._load_loc()

    def clipboard_op(self, cut=False):
        sel = self.selected_entries()
        loc = self.tabs[self.active_tab]["loc"]
        if not sel:
            return
        if loc[0] == "zip":
            self._zip_extract(sel, to_clipboard=True)
            return
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(e.path) for e in sel])
        # Preferred DropEffect: 2=copy, 5=move (Explorer-compatible)
        mime.setData("Preferred DropEffect",
                     (5 if cut else 2).to_bytes(4, "little"))
        QApplication.clipboard().setMimeData(mime)
        self.selection_text.setText(
            f"{bn(len(sel))}টি {'কাট' if cut else 'কপি'} করা হয়েছে")

    def paste(self):
        folder = self._current_folder()
        if not folder:
            return
        mime = QApplication.clipboard().mimeData()
        if not mime.hasUrls():
            return
        paths = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
        raw = mime.data("Preferred DropEffect")
        cut = bool(raw) and int.from_bytes(bytes(raw)[:4], "little") == 5
        self._transfer(paths, folder, move=cut)
        if cut:
            QApplication.clipboard().clear()

    def _transfer(self, paths, folder, move=False):
        undo = []
        for src in paths:
            if not os.path.exists(src):
                continue
            dst = os.path.join(folder, os.path.basename(src.rstrip("\\/")))
            if os.path.abspath(dst) == os.path.abspath(src):
                continue
            if os.path.exists(dst):
                choice = self._collision_dialog(dst)
                if choice == "skip":
                    continue
                if choice == "rename":
                    dst = core.unique_path(dst)
                elif choice == "replace":
                    try:
                        from send2trash import send2trash
                        send2trash(dst)
                    except Exception:
                        continue
            try:
                if move:
                    shutil.move(src, dst)
                    undo.append((dst, src))
                elif os.path.isdir(src):
                    shutil.copytree(src, dst)
                else:
                    shutil.copy2(src, dst)
            except OSError as exc:
                QMessageBox.warning(self, core.APP_NAME, f"সমস্যা:\n{exc}")
        if undo:
            self.undo_stack.append(undo)
        self._load_loc()

    def _collision_dialog(self, dst):
        box = QMessageBox(self)
        box.setWindowTitle("একই নামের ফাইল আছে")
        box.setText(f"\"{os.path.basename(dst)}\" ইতিমধ্যে আছে। কী করবেন?")
        skip = box.addButton("বাদ দিন", QMessageBox.RejectRole)
        rename = box.addButton("নতুন নামে রাখুন", QMessageBox.AcceptRole)
        replace = box.addButton("Recycle Bin-এ পাঠিয়ে বদলান",
                                QMessageBox.DestructiveRole)
        box.setDefaultButton(skip)
        box.exec()
        clicked = box.clickedButton()
        return ("rename" if clicked is rename else
                "replace" if clicked is replace else "skip")

    def rename_selected(self):
        sel = self.selected_entries()
        if len(sel) != 1 or self.tabs[self.active_tab]["loc"][0] == "zip":
            return
        e = sel[0]
        name, ok = QInputDialog.getText(self, "রিনেম", "নতুন নাম:", text=e.name)
        if not ok or not name.strip() or name == e.name:
            return
        dst = os.path.join(os.path.dirname(e.path), name.strip())
        if os.path.exists(dst):
            QMessageBox.warning(self, core.APP_NAME, "ওই নামে ইতিমধ্যে আছে।")
            return
        try:
            os.rename(e.path, dst)
            self.undo_stack.append([(dst, e.path)])
            self._reload_current()
        except OSError as exc:
            QMessageBox.warning(self, core.APP_NAME, str(exc))

    def new_folder(self):
        folder = self._current_folder()
        if not folder:
            return
        name, ok = QInputDialog.getText(self, "নতুন ফোল্ডার", "নাম:",
                                        text="নতুন ফোল্ডার")
        if ok and name.strip():
            try:
                os.makedirs(core.unique_path(os.path.join(folder, name.strip())))
                self._load_loc()
            except OSError as exc:
                QMessageBox.warning(self, core.APP_NAME, str(exc))

    def zip_selected(self):
        sel = self.selected_entries()
        folder = self._current_folder()
        if not sel or not folder:
            return
        name = (os.path.splitext(sel[0].name)[0] if len(sel) == 1
                else "archive") + ".zip"
        try:
            core.make_zip([e.path for e in sel], os.path.join(folder, name))
            self._load_loc()
        except OSError as exc:
            QMessageBox.warning(self, core.APP_NAME, str(exc))

    def unzip_selected(self):
        sel = [e for e in self.selected_entries() if e.ext == ".zip"]
        folder = self._current_folder()
        if not sel or not folder:
            return
        for e in sel:
            dest = os.path.join(folder, os.path.splitext(e.name)[0])
            os.makedirs(core.unique_path(dest), exist_ok=True)
            core.ZipBrowse(e.path).extract_all(dest)
        self._load_loc()

    def _zip_extract(self, sel, to_clipboard=False):
        loc = self.tabs[self.active_tab]["loc"]
        if loc[0] != "zip" or not self.zip_browse:
            return
        if to_clipboard:
            import tempfile
            dest = tempfile.mkdtemp(prefix="fmqt-")
        else:
            dest = os.path.dirname(loc[1])
            if not self._confirm("ZIP থেকে বের করুন",
                                 f"{len(sel)}টি আইটেম \"{dest}\"-এ বের করা হবে। নিশ্চিত?"):
                return
        out = self.zip_browse.extract([e.path for e in sel], dest)
        if to_clipboard and out:
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(p) for p in out])
            QApplication.clipboard().setMimeData(mime)
            self.selection_text.setText(f"{bn(len(out))}টি কপি করা হয়েছে (ZIP থেকে)")
        elif out:
            self.navigate(("folder", dest))

    def undo(self):
        if self.undo_stack:
            core.undo_moves(self.undo_stack.pop())
            self._load_loc()

    def _context_menu(self, pos):
        view = self.view if self.view_mode == "list" else self.grid
        idx = view.indexAt(pos)
        if idx.isValid() and not view.selectionModel().isSelected(idx):
            view.setCurrentIndex(idx)
        menu = QMenu(self)
        loc = self.tabs[self.active_tab]["loc"]
        actions = [("খুলুন", self.open_selected)]
        if loc[0] == "zip":
            actions += [("এখানে বের করুন", lambda: self._zip_extract(
                            self.selected_entries())),
                        ("কপি", lambda: self.clipboard_op())]
        else:
            actions += [("কপি", lambda: self.clipboard_op()),
                        ("কাট", lambda: self.clipboard_op(cut=True)),
                        ("পেস্ট", self.paste),
                        ("রিনেম", self.rename_selected),
                        ("ZIP করুন", self.zip_selected),
                        ("ZIP খুলুন (এখানে)", self.unzip_selected),
                        ("পাথ কপি করুন", self._copy_path),
                        ("ফোল্ডারে দেখান", self.show_in_folder),
                        ("Recycle Bin-এ পাঠান", self.delete_selected)]
        for text, fn in actions:
            menu.addAction(text, fn)
        menu.exec(view.viewport().mapToGlobal(pos))

    def _copy_path(self):
        sel = self.selected_entries()
        if sel:
            QApplication.clipboard().setText("\n".join(e.path for e in sel))

    # ------------------------------------------------------------ smart tools
    def smart_view(self, kind):
        if kind == "dup":
            self._run_duplicates()
            return
        self.navigate(("smart", kind))

    def _run_duplicates(self):
        folder = self._current_folder() or self.home
        self.status_text.setText(f"ডুপ্লিকেট খোঁজা হচ্ছে: {folder} …")
        self.index_bar.show()

        def work():
            groups = core.find_duplicates([folder])
            entries = []
            for size, paths in groups:
                for p in paths:
                    entries.append(Entry(p, os.path.basename(p), size,
                                         os.path.getmtime(p), False))
            waste = sum(s * (len(ps) - 1) for s, ps in groups)
            QTimer.singleShot(0, lambda: self._dup_done(entries, groups, waste))

        threading.Thread(target=work, daemon=True).start()

    def _dup_done(self, entries, groups, waste):
        self.dup_entries = entries
        self.index_bar.hide()
        self.status_text.setText(
            f"ডুপ্লিকেট: {bn(len(groups))} গ্রুপ · অপচয় {core.fmt_size(waste)}")
        self.navigate(("smart", "dup"))

    def organize_current(self):
        folder = self._current_folder()
        if not folder:
            QMessageBox.information(self, core.APP_NAME,
                                    "আগে একটা ফোল্ডার খুলুন, তারপর অর্গানাইজ করুন।")
            return
        plan = core.organize_plan(folder)
        if not plan:
            QMessageBox.information(self, core.APP_NAME,
                                    "সাজানোর মতো ফাইল নেই।")
            return
        preview = "\n".join(f"{os.path.basename(s)}  →  "
                            f"{os.path.basename(os.path.dirname(d))}/"
                            for s, d in plan[:15])
        if len(plan) > 15:
            preview += f"\n…আরও {len(plan) - 15}টি"
        if not self._confirm(
                "অর্গানাইজ করুন",
                f"{len(plan)}টি ফাইল টাইপ অনুযায়ী ফোল্ডারে সাজানো হবে:\n\n"
                f"{preview}\n\nনিশ্চিত? (Ctrl+Z দিয়ে ফেরত আনা যাবে)"):
            return
        self.undo_stack.append(core.execute_moves(plan))
        self._load_loc()

    def html_report(self):
        folder = self._current_folder() or self.home
        entries = self._read_folder(folder)
        rows = "".join(
            f"<tr><td>{e.name}</td><td>{core.fmt_size(e.size)}</td>"
            f"<td>{core.fmt_date(e.mtime)}</td></tr>" for e in entries)
        html = (f"<!DOCTYPE html><html lang='bn'><head><meta charset='utf-8'>"
                f"<title>ফাইল রিপোর্ট</title><style>body{{font-family:sans-serif;"
                f"margin:24px}}table{{border-collapse:collapse}}td,th{{border:1px "
                f"solid #ddd;padding:6px 10px}}</style></head><body>"
                f"<h1>ফাইল রিপোর্ট — {folder}</h1><p>{len(entries)}টি আইটেম</p>"
                f"<table><tr><th>নাম</th><th>সাইজ</th><th>তারিখ</th></tr>{rows}"
                f"</table><footer>ডেভেলপার: {core.DEVELOPER} · "
                f"<a href='{core.DEVELOPER_URL}'>{core.DEVELOPER_URL}</a></footer>"
                f"</body></html>")
        path = os.path.join(os.path.expanduser("~/Desktop"), "File-Report.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(html)
        self._open_external(path)

    def _add_favorite(self):
        folder = self._current_folder()
        if not folder:
            return
        favs = self._favorites()
        if folder not in favs:
            favs.append(folder)
            with open(os.path.join(core.app_data_dir(), "favorites.txt"),
                      "w", encoding="utf-8") as fh:
                fh.write("\n".join(favs))
            self._load_favorites()

    def _favorites(self):
        p = os.path.join(core.app_data_dir(), "favorites.txt")
        if os.path.exists(p):
            return [l.strip() for l in open(p, encoding="utf-8") if l.strip()]
        return []

    def _load_favorites(self):
        while self.fav_layout.count():
            item = self.fav_layout.takeAt(0)
            if item.widget():
                self._side_all = [b for b in self._side_all if b is not item.widget()]
                item.widget().deleteLater()
        for path in self._favorites():
            b = QPushButton(os.path.basename(path) or path)
            b.setObjectName("side")
            b.setIcon(qicon("star", 16, T["accent_text"]))
            b.setProperty("icon_name", "star")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, p=path: self.navigate(("folder", p)))
            self.fav_layout.addWidget(b)
            self._side_all.append(b)
            self.side_buttons[path] = b

    # ------------------------------------------------------------------ search
    def _on_search_text(self, text):
        self.search.set_has_text(bool(text))
        if not core.tokens(text):
            self._search_pending = False
            self._exit_search()
            return
        self.strip.setCurrentIndex(1)
        if not self._search_pending:          # one run per event-loop turn
            self._search_pending = True
            QTimer.singleShot(0, self._run_search)

    def _set_filter(self, key):
        self.search_filter = key
        if core.tokens(self.search_box.text()):
            self._run_search()

    def _run_search(self):
        self._search_pending = False
        toks = core.tokens(self.search_box.text())
        if not toks:
            return
        if not self.mem.ready:
            self.sum_label.setText("ইনডেক্স লোড হচ্ছে… একটু পরেই রেজাল্ট আসবে")
            self._want_search = True
            return
        if not self.searching:
            self._saved = {"scroll": self.view.verticalScrollBar().value(),
                           "path": (self.selected_entries() or [None])[0]}
            self.searching = True
            self._update_chrome()
        t0 = time.perf_counter()
        entries, total, capped = self.mem.search(self.search_box.text(), self.search_filter)
        ms = (time.perf_counter() - t0) * 1000
        self.entries = entries
        self._sort_entries()
        self._apply_entries(two=True, toks=toks)
        self.search.badge.setText(f"{ms:.1f} ms" if ms < 10 else f"{ms:.0f} ms")
        self.sum_label.setText(
            f"পুরো পিসিতে {bn(total)}{'+' if capped else ''}টি মিলেছে")
        if len(self.entries):
            self.view.setCurrentIndex(self.model.index(0))

    def _exit_search(self):
        if not self.searching:
            self.strip.setCurrentIndex(0)
            return
        self._clear_search(silent=False)

    def _clear_search(self, silent):
        """Leave search mode. silent=True: caller navigates next, skip reload."""
        was = self.searching
        self.searching = False
        self._search_pending = False
        self.search_box.blockSignals(True)
        self.search_box.clear()
        self.search_box.blockSignals(False)
        self.search.set_has_text(False)
        self.strip.setCurrentIndex(0)
        if was and not silent:
            self._load_loc()
            if self._saved:
                self.view.verticalScrollBar().setValue(self._saved["scroll"])

    # ------------------------------------------------------------------- index
    def _start_indexing(self):
        total = self.db.count()
        if total:
            self.status_text.setText("ইনডেক্স মেমোরিতে লোড হচ্ছে…")
            self._reload_mem()
        roots = [self.home] if os.environ.get("FMQT_HOME") else core.fixed_drives()
        self.worker = IndexWorker(self.db.db_path, roots)
        self.worker.progress.connect(self._index_progress)
        self.worker.finished_all.connect(self._index_done)
        self.worker.start()

    def _reload_mem(self):
        if self.mem_loader is not None and self.mem_loader.isRunning():
            self.mem_dirty = True
            return
        self.mem_loader = MemLoader(self.mem, self.db.db_path)
        self.mem_loader.done.connect(self._mem_ready)
        self.mem_loader.start()

    def _mem_ready(self, count):
        self._set_ready_status(count)
        if self.mem_dirty:
            self.mem_dirty = False
            self._reload_mem()
            return
        if getattr(self, "_want_search", False):
            self._want_search = False
            self._run_search()

    def _set_ready_status(self, count):
        self.status_dot.setStyleSheet(f"color:{T['okdot']};font-size:10px;")
        self.status_text.setText(
            f"ইনডেক্স তৈরি ✓ {bn(count)}টি ফাইল · সার্চ সাথে সাথে")

    def _index_progress(self, found, seconds, root):
        self.index_bar.show()
        self.status_dot.setStyleSheet("color:#F5A623;font-size:10px;")
        self.status_text.setText(
            f"ইনডেক্স তৈরি হচ্ছে… {bn(found)}টি ফাইল পাওয়া গেছে · "
            f"{seconds:.0f} সেকেন্ড ({root})")

    def _index_done(self, total):
        self.index_bar.hide()
        self._set_ready_status(total)
        self._reload_mem()

    def _start_watcher(self):
        self.watcher = QFileSystemWatcher(self)
        for path in [self.home] + core.fixed_drives():
            if os.path.isdir(path):
                self.watcher.addPath(path)
        self._mem_timer = QTimer(self)
        self._mem_timer.setSingleShot(True)
        self._mem_timer.setInterval(10000)
        self._mem_timer.timeout.connect(self._reload_mem)

        def changed(p):
            threading.Thread(target=self.db.refresh_dir, args=(p,), daemon=True).start()
            self._mem_timer.start()
        self.watcher.directoryChanged.connect(changed)

    # ---------------------------------------------------------------- events
    def eventFilter(self, obj, event):
        if obj is self.search_box and event.type() == QEvent.KeyPress:
            key = event.key()
            n = len(self.entries)
            cur = self.view.currentIndex().row()
            step = {Qt.Key_Down: 1, Qt.Key_Up: -1, Qt.Key_PageDown: 8,
                    Qt.Key_PageUp: -8}.get(key)
            if step and n:
                row = 0 if cur < 0 else max(0, min(n - 1, cur + step))
                self.view.setCurrentIndex(self.model.index(row))
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                if cur >= 0:
                    self._activate_row(cur)
                return True
            if key == Qt.Key_Escape:
                if self.search_box.text():
                    self.search_box.clear()
                else:
                    self.search_box.clearFocus()
                    self.view.setFocus()
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        key, mods = event.key(), event.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        typing = isinstance(self.focusWidget(), QLineEdit)
        if (ctrl and key == Qt.Key_K) or (key == Qt.Key_Slash and not typing):
            self.search_box.setFocus()
            self.search_box.selectAll()
        elif ctrl and key == Qt.Key_T:
            self.new_tab(self.tabs[self.active_tab]["loc"])
        elif ctrl and key == Qt.Key_W:
            self.close_tab()
        elif ctrl and key == Qt.Key_C and not typing:
            self.clipboard_op()
        elif ctrl and key == Qt.Key_X and not typing:
            self.clipboard_op(cut=True)
        elif ctrl and key == Qt.Key_V and not typing:
            self.paste()
        elif ctrl and key == Qt.Key_Z and not typing:
            self.undo()
        elif key == Qt.Key_Delete and not typing:
            self.delete_selected()
        elif key == Qt.Key_F2:
            self.rename_selected()
        elif mods & Qt.AltModifier and key == Qt.Key_Left:
            self.go_back()
        elif mods & Qt.AltModifier and key == Qt.Key_Right:
            self.go_forward()
        elif key == Qt.Key_Escape and self.searching:
            self.search_box.clear()
        elif key == Qt.Key_Backspace and not typing:
            self.go_up()
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not getattr(self, "_sized", False):
            self._sized = True
            self._fit_panels()

    def changeEvent(self, event):
        if event.type() == QEvent.ActivationChange:
            self.view.viewport().update()
            self.grid.viewport().update()
        super().changeEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        folder = self._current_folder()
        if folder:
            paths = [u.toLocalFile() for u in event.mimeData().urls()
                     if u.isLocalFile()]
            self._transfer(paths, folder, move=False)

    def closeEvent(self, event):
        if hasattr(self, "worker") and self.worker.isRunning():
            self.worker.stop_flag.set()
            self.worker.wait(1500)
        if self.mem_loader is not None and self.mem_loader.isRunning():
            self.mem_loader.wait(3000)
        self.db.close()          # index already persisted incrementally
        super().closeEvent(event)


def run(argv):
    sys.setswitchinterval(0.001)          # keep the UI thread responsive while indexing
    app = QApplication(argv)
    app.setStyle("Fusion")
    load_fonts()
    app.setFont(ui_font(14))
    dark = "--theme=dark" in argv or system_is_dark()
    if "--theme=light" in argv:
        dark = False
    apply_theme(app, dark)
    win = ManagerWindow()
    try:
        app.styleHints().colorSchemeChanged.connect(
            lambda *_: (apply_theme(app, system_is_dark()), win.retheme()))
    except Exception:
        pass
    win.show()
    shot = next((a.split("=", 1)[1] for a in argv if a.startswith("--screenshot=")), None)
    if shot:
        query = next((a.split("=", 1)[1] for a in argv if a.startswith("--search=")), None)
        filt = next((a.split("=", 1)[1] for a in argv if a.startswith("--filter=")), None)

        def grab():
            if query:
                if filt:
                    win.filter_seg.set_key(filt, animate=False)
                    win.search_filter = filt
                win.search_box.setText(query)
                win._run_search()
            QTimer.singleShot(600, lambda: (win.grab().save(shot), app.quit()))
        QTimer.singleShot(1500, grab)
    return app.exec()
