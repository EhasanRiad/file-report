"""ফাইল ম্যানেজার — Qt UI (সাদা খাতা design, matches approved demo)."""
import os
import shutil
import subprocess
import sys
import threading
import time

from PySide6.QtCore import (QEvent, QFileSystemWatcher, QMimeData, QPoint,
                            QRectF, QSize, Qt, QThread, QTimer, QUrl, Signal)
from PySide6.QtGui import (QColor, QDrag, QFont, QFontDatabase, QIcon,
                           QPainter, QPainterPath, QPixmap, QShortcut,
                           QKeySequence)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox,
                               QDialog, QFrame, QGraphicsDropShadowEffect,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QTableWidget,
                               QTableWidgetItem, QTextEdit, QVBoxLayout,
                               QWidget)

import core
from core import Entry

CREAM = "#F5EFE3"; CARD = "#FFFFFF"; GREEN = "#006B4F"; GREEN_D = "#00543D"
GREEN_T = "#E0F0E9"; RED = "#E63946"; INK = "#1E2A26"; GREY = "#7A8078"
BEIGE = "#EFE7D8"; LINE = "#E8E0D0"; AMBER = "#F5A623"
TYPE_COLORS = {".pdf": "#D64545", ".doc": "#3B6FD4", ".docx": "#3B6FD4",
               ".xls": "#1E8A5A", ".xlsx": "#1E8A5A", ".ppt": "#E07B39",
               ".pptx": "#E07B39", ".jpg": "#D63384", ".jpeg": "#D63384",
               ".png": "#D63384", ".gif": "#D63384", ".mp4": "#7C4DC4",
               ".mkv": "#7C4DC4", ".mp3": "#7C4DC4", ".zip": "#E8A013",
               ".rar": "#E8A013", ".exe": "#5A6B62", ".txt": "#8A94A6"}
IMAGE_EXTS = core.CATEGORIES["ছবি"] - {".svg", ".ico", ".heic"}
TEXT_EXTS = {".txt", ".md", ".csv", ".log", ".json", ".py", ".html", ".xml"}


def load_fonts():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for name in ("HindSiliguri-Regular.ttf", "HindSiliguri-Medium.ttf",
                 "HindSiliguri-SemiBold.ttf", "HindSiliguri-Bold.ttf"):
        p = os.path.join(base, "fonts", name)
        if os.path.exists(p):
            QFontDatabase.addApplicationFont(p)


def ui_font(size=11, bold=False):
    f = QFont("Hind Siliguri", size)
    f.setBold(bold)
    return f


def shadow(widget, blur=28, dy=6):
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur); eff.setOffset(0, dy)
    eff.setColor(QColor(90, 75, 50, 45))
    widget.setGraphicsEffect(eff)


def card(parent=None):
    w = QFrame(parent)
    w.setObjectName("card")
    w.setAttribute(Qt.WA_StyledBackground, True)
    shadow(w)
    return w


def pill(text, primary=False, danger=False, parent=None):
    b = QPushButton(text, parent)
    b.setObjectName("pillPrimary" if primary else
                    "pillDanger" if danger else "pill")
    b.setCursor(Qt.PointingHandCursor)
    b.setFont(ui_font(11, primary or danger))
    return b


def tile_icon(entry, size=36):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if entry.is_dir:
        p.setBrush(QColor(AMBER)); p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(1, size * .18, size * .52, size * .3), 4, 4)
        p.drawRoundedRect(QRectF(1, size * .3, size - 2, size * .62), 6, 6)
    else:
        color = TYPE_COLORS.get(entry.ext, "#8A94A6")
        p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(2, 2, size - 4, size - 4), 9, 9)
        p.setPen(QColor("white"))
        letter = (entry.ext[1:2] or "?").upper()
        p.setFont(ui_font(int(size * .42), bold=True))
        p.drawText(pm.rect(), Qt.AlignCenter, letter)
    p.end()
    return QIcon(pm)


QSS = f"""
QWidget {{ font-family: "Hind Siliguri", "Nirmala UI", sans-serif; color: {INK}; }}
QFrame#card {{ background: {CARD}; border: 1px solid transparent; border-radius: 24px; }}
QLineEdit#search {{ background: transparent; border: none; font-size: 16px; }}
QPushButton#pill {{ background: {BEIGE}; border: 1px solid {BEIGE}; border-radius: 20px;
    padding: 8px 18px; font-size: 14px; }}
QPushButton#pill:hover {{ background: #E6DBC4; }}
QPushButton#pillPrimary {{ background: {GREEN}; color: white; border: 1px solid {GREEN};
    border-radius: 20px; padding: 8px 20px; font-size: 14px; }}
QPushButton#pillPrimary:hover {{ background: {GREEN_D}; }}
QPushButton#pillDanger {{ background: #FDE8E9; color: {RED}; border: 1px solid #FDE8E9;
    border-radius: 20px; padding: 8px 18px; font-size: 14px; }}
QPushButton#side {{ background: transparent; border: none; border-radius: 14px;
    padding: 7px 12px; text-align: left; font-size: 15px; }}
QPushButton#side:hover {{ background: #F7F2E7; }}
QPushButton#side[active="true"] {{ background: {GREEN_T}; color: {GREEN_D}; font-weight: bold; }}
QPushButton#tab {{ background: {BEIGE}; border: 1px solid {BEIGE}; border-radius: 20px;
    padding: 8px 18px; font-size: 14px; }}
QPushButton#tab[active="true"] {{ background: {GREEN}; color: white; font-weight: bold; border-color: {GREEN}; }}
QPushButton#winBtn {{ background: {BEIGE}; border-radius: 20px;
    min-width: 40px; min-height: 40px; font-size: 15px; }}
QPushButton#winClose {{ background: #FDE8E9; color: {RED};
    border-radius: 20px; min-width: 40px; min-height: 40px; font-size: 15px; }}
QTableWidget {{ background: transparent; border: none; gridline-color: transparent;
    font-size: 15px; selection-background-color: {GREEN_T}; selection-color: {INK}; }}
QTableWidget::item {{ padding: 4px 6px; border: none; }}
QHeaderView::section {{ background: white; border: none; color: {GREY};
    font-weight: bold; font-size: 13px; padding: 6px; }}
QListWidget {{ background: transparent; border: none; font-size: 15px;
    selection-background-color: {GREEN_T}; selection-color: {INK}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #D8CDB4; border-radius: 5px; min-height: 40px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QLabel#section {{ color: {GREY}; font-weight: bold; font-size: 13px; }}
QLabel#badge {{ background: {BEIGE}; border-radius: 12px; padding: 2px 10px;
    font-size: 12px; font-weight: bold; }}
QLabel#badgeRed {{ background: #FDE8E9; color: {RED}; border-radius: 12px;
    padding: 2px 10px; font-size: 12px; font-weight: bold; }}
QProgressBar {{ background: {BEIGE}; border: 1px solid transparent; border-radius: 5px; height: 10px; }}
QProgressBar::chunk {{ background: {GREEN}; border-radius: 5px; }}
QMenu {{ background: white; border: 1px solid {LINE}; border-radius: 14px; padding: 6px; }}
QMenu::item {{ padding: 8px 22px; border-radius: 9px; }}
QMenu::item:selected {{ background: {GREEN_T}; }}
QTableWidget::indicator {{ width: 20px; height: 20px; border: 2px solid {LINE};
    border-radius: 6px; background: white; }}
QTableWidget::indicator:checked {{ background: {GREEN}; border-color: {GREEN}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
"""


class SearchPill(QFrame):
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        focused = self.property("focus")
        p.setBrush(QColor("#FAF7F0"))
        p.setPen(QColor(GREEN if focused else LINE))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 26, 26)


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


class ManagerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(core.APP_NAME)
        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(1440, 920)
        self.setMinimumSize(1020, 640)
        self.setAcceptDrops(True)

        self.home = os.environ.get("FMQT_HOME") or os.path.expanduser("~")
        self.db = core.IndexDB()
        self.tabs = []
        self.active_tab = 0
        self.entries = []
        self.view_mode = "list"
        self.sort_key, self.sort_rev = "name", False
        self.undo_stack = []
        self.zip_browse = None
        self.search_filter = "all"
        self._drag_pos = None
        self._resize_edge = None

        self._build_ui()
        self.new_tab(("folder", self.home))
        self._start_indexing()
        self._start_watcher()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(14)
        outer.addWidget(self._top_bar())

        mid = QHBoxLayout()
        mid.setSpacing(14)
        mid.addWidget(self._sidebar(), 0)
        mid.addWidget(self._main_card(), 1)
        mid.addWidget(self._preview_card(), 0)
        outer.addLayout(mid, 1)
        outer.addWidget(self._status_bar())
        self._build_search_overlay()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 26, 26)
        p.fillPath(path, QColor(CREAM))

    def _top_bar(self):
        bar = card()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(20, 12, 16, 12)
        lay.setSpacing(14)
        logo = QLabel("ফা")
        logo.setFixedSize(46, 46)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet(f"background:{GREEN};color:white;border-radius:13px;"
                           "font-size:21px;font-weight:bold;")
        lay.addWidget(logo)
        title = QLabel(core.APP_NAME)
        title.setFont(ui_font(17, bold=True))
        lay.addWidget(title)
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{RED};font-size:13px;")
        lay.addWidget(dot)
        lay.addStretch(1)

        self.search_pill = SearchPill()
        self.search_pill.setObjectName("searchPill")
        self.search_pill.setFixedWidth(620)
        sl = QHBoxLayout(self.search_pill)
        sl.setContentsMargins(18, 4, 10, 4)
        magn = QLabel("⌕")
        magn.setStyleSheet(f"color:{GREY};font-size:22px;")
        sl.addWidget(magn)
        self.search_box = QLineEdit()
        self.search_box.setObjectName("search")
        self.search_box.setPlaceholderText("সার্চ করুন — লিখতে লিখতেই রেজাল্ট…")
        self.search_box.textChanged.connect(self._on_search_text)
        self.search_box.installEventFilter(self)
        sl.addWidget(self.search_box, 1)
        self.search_badge = QLabel("Ctrl + K")
        self.search_badge.setObjectName("badge")
        sl.addWidget(self.search_badge)
        lay.addWidget(self.search_pill)
        lay.addStretch(1)

        for text, obj, fn in (("—", "winBtn", self.showMinimized),
                              ("▢", "winBtn", self._toggle_max),
                              ("✕", "winClose", self.close)):
            b = QPushButton(text)
            b.setObjectName(obj)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            lay.addWidget(b)
        self.top_bar = bar
        return bar

    def _toggle_max(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def _side_item(self, layout, text, color, fn, badge=None, badge_red=False):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{color};font-size:11px;")
        row.addWidget(dot)
        b = QPushButton(text)
        b.setObjectName("side")
        b.setAttribute(Qt.WA_StyledBackground, True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(fn)
        row.addWidget(b, 1)
        if badge:
            lab = QLabel(badge)
            lab.setObjectName("badgeRed" if badge_red else "badge")
            row.addWidget(lab)
        layout.addLayout(row)
        return b

    def _sidebar(self):
        side = card()
        side.setFixedWidth(292)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.viewport().setStyleSheet("background:transparent;")
        inner = QWidget()
        inner.setAttribute(Qt.WA_StyledBackground, True)
        inner.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(20, 18, 16, 16)
        lay.setSpacing(4)

        def section(t):
            lab = QLabel(t); lab.setObjectName("section")
            lay.addSpacing(8); lay.addWidget(lab); lay.addSpacing(4)

        section("দ্রুত অ্যাক্সেস")
        self.side_buttons = {}
        quick = [("হোম", self.home, GREEN),
                 ("Downloads", os.path.join(self.home, "Downloads"), "#3B6FD4"),
                 ("Desktop", os.path.join(self.home, "Desktop"), "#7C4DC4"),
                 ("Documents", os.path.join(self.home, "Documents"), AMBER),
                 ("ছবি", os.path.join(self.home, "Pictures"), "#D63384")]
        for name, path, color in quick:
            b = self._side_item(lay, name, color,
                                lambda _=False, p=path: self.navigate(("folder", p)))
            self.side_buttons[path] = b
        self._side_item(lay, "পছন্দের ফোল্ডার", RED, self._add_favorite)
        self.fav_layout = QVBoxLayout()
        lay.addLayout(self.fav_layout)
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
            head = QHBoxLayout()
            name_lab = QLabel(label); name_lab.setFont(ui_font(11, bold=True))
            size_lab = QLabel(f"{core.fmt_size(used)} / {core.fmt_size(total)}")
            size_lab.setStyleSheet(f"color:{GREY};font-size:12px;")
            name_btn = QPushButton(label)
            name_btn.setObjectName("side")
            name_btn.setAttribute(Qt.WA_StyledBackground, True)
            name_btn.setFont(ui_font(11, bold=True))
            name_btn.clicked.connect(
                lambda _=False, p=drive: self.navigate(("folder", p)))
            head.addWidget(name_btn); head.addStretch(1); head.addWidget(size_lab)
            lay.addLayout(head)
            from PySide6.QtWidgets import QProgressBar
            bar = QProgressBar()
            bar.setAttribute(Qt.WA_StyledBackground, True)
            bar.setRange(0, 100)
            frac = int(used * 100 / total) if total else 0
            bar.setValue(frac)
            bar.setTextVisible(False)
            bar.setFixedHeight(10)
            bar.setStyleSheet(
                f"QProgressBar{{background:{BEIGE};border:1px solid {BEIGE};"
                f"border-radius:5px;}}QProgressBar::chunk{{background:"
                f"{RED if frac > 85 else GREEN};border-radius:5px;}}")
            lay.addWidget(bar)

        section("স্মার্ট টুলস")
        self._side_item(lay, "ডুপ্লিকেট ফাইল", RED, lambda: self.smart_view("dup"))
        self._side_item(lay, "পুরনো ফাইল", AMBER, lambda: self.smart_view("old"))
        self._side_item(lay, "বড় ফাইল", "#3B6FD4", lambda: self.smart_view("big"))
        self._side_item(lay, "অর্গানাইজ করুন", GREEN, self.organize_current)
        self._side_item(lay, "ডিস্ক অ্যানালাইসিস", "#7C4DC4",
                        lambda: self.smart_view("disk"))
        self._side_item(lay, "ফাইল রিপোর্ট (HTML)", GREY, self.html_report)

        lay.addStretch(1)
        credit = QLabel(f"ডেভেলপার: {core.DEVELOPER.split(' /')[0]}")
        credit.setStyleSheet(f"color:{GREY};font-size:13px;")
        lay.addWidget(credit)
        scroll.setWidget(inner)
        wrap = QVBoxLayout(side)
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.addWidget(scroll)
        return side

    def _main_card(self):
        main = card()
        lay = QVBoxLayout(main)
        lay.setContentsMargins(20, 16, 16, 14)
        lay.setSpacing(10)
        self.tab_row = QHBoxLayout()
        self.tab_row.setSpacing(8)
        lay.addLayout(self.tab_row)

        nav = QHBoxLayout()
        nav.setSpacing(8)
        for text, fn in (("‹", self.go_back), ("›", self.go_forward),
                         ("উপরে", self.go_up)):
            b = pill(text); b.clicked.connect(fn); nav.addWidget(b)
        self.crumb = QLabel("")
        self.crumb.setFont(ui_font(12, bold=True))
        nav.addWidget(self.crumb, 1)
        lay.addLayout(nav)

        tools = QHBoxLayout()
        tools.setSpacing(8)
        for text, fn, primary in (
                ("নতুন ফোল্ডার", self.new_folder, True),
                ("কপি", lambda: self.clipboard_op(cut=False), False),
                ("পেস্ট", self.paste, False),
                ("ZIP করুন", self.zip_selected, False),
                ("রিনেম", self.rename_selected, False)):
            b = pill(text, primary=primary)
            b.clicked.connect(fn)
            tools.addWidget(b)
        tools.addStretch(1)
        self.view_btn = pill("লিস্ট | গ্রিড")
        self.view_btn.clicked.connect(self.toggle_view)
        tools.addWidget(self.view_btn)
        lay.addLayout(tools)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["", "নাম", "সাইজ", "তারিখ", "টাইপ"])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setDragEnabled(True)
        self.table.setAcceptDrops(True)
        self.table.setDragDropMode(QAbstractItemView.DragDrop)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Fixed)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.Fixed)
        hdr.setSectionResizeMode(3, QHeaderView.Fixed)
        hdr.setSectionResizeMode(4, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 42)
        self.table.setColumnWidth(2, 104)
        self.table.setColumnWidth(3, 118)
        self.table.setColumnWidth(4, 92)
        hdr.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hdr.sectionClicked.connect(self._sort_by)
        self.table.doubleClicked.connect(lambda idx: self.open_entry(idx.row()))
        self.table.itemSelectionChanged.connect(self._on_selection)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.viewport().installEventFilter(self)
        lay.addWidget(self.table, 1)

        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(52, 52))
        self.grid.setGridSize(QSize(118, 104))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.doubleClicked.connect(lambda idx: self.open_entry(idx.row()))
        self.grid.itemSelectionChanged.connect(self._on_selection)
        self.grid.hide()
        lay.addWidget(self.grid, 1)
        return main

    def _preview_card(self):
        prev = card()
        prev.setFixedWidth(330)
        lay = QVBoxLayout(prev)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        self.preview_area = QLabel()
        self.preview_area.setFixedHeight(190)
        self.preview_area.setAlignment(Qt.AlignCenter)
        self.preview_area.setStyleSheet(
            f"background:#FAF5EA;border-radius:18px;color:{GREY};font-size:15px;")
        self.preview_area.setText("কিছু নির্বাচন করুন")
        self.preview_area.setWordWrap(True)
        lay.addWidget(self.preview_area)
        self.preview_name = QLabel("")
        self.preview_name.setFont(ui_font(13, bold=True))
        self.preview_name.setWordWrap(True)
        lay.addWidget(self.preview_name)
        self.preview_details = QLabel("")
        self.preview_details.setStyleSheet("font-size:14px;")
        self.preview_details.setWordWrap(True)
        lay.addWidget(self.preview_details)
        lay.addStretch(1)
        row = QHBoxLayout()
        b = pill("খুলুন", primary=True)
        b.clicked.connect(lambda: self.open_selected())
        row.addWidget(b)
        b2 = pill("ফোল্ডারে দেখান")
        b2.clicked.connect(self.show_in_folder)
        row.addWidget(b2)
        lay.addLayout(row)
        dele = pill("Recycle Bin-এ পাঠান", danger=True)
        dele.clicked.connect(self.delete_selected)
        lay.addWidget(dele, 0, Qt.AlignLeft)
        return prev

    def _status_bar(self):
        bar = card()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(20, 8, 20, 8)
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet(f"color:{AMBER};")
        lay.addWidget(self.status_dot)
        self.status_text = QLabel("ইনডেক্স লোড হচ্ছে…")
        self.status_text.setFont(ui_font(11, bold=True))
        self.status_text.setStyleSheet(f"color:{GREEN_D};")
        lay.addWidget(self.status_text)
        from PySide6.QtWidgets import QProgressBar
        self.index_bar = QProgressBar()
        self.index_bar.setAttribute(Qt.WA_StyledBackground, True)
        self.index_bar.setRange(0, 0)
        self.index_bar.setTextVisible(False)
        self.index_bar.setFixedWidth(220)
        lay.addWidget(self.index_bar)
        lay.addStretch(1)
        self.selection_text = QLabel("")
        self.selection_text.setStyleSheet(f"color:{GREY};")
        lay.addWidget(self.selection_text)
        return bar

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
        for i, tab in enumerate(self.tabs):
            name = self._loc_name(tab["loc"])
            b = QPushButton(name + ("  ×" if len(self.tabs) > 1 else ""))
            b.setObjectName("tab")
            b.setAttribute(Qt.WA_StyledBackground, True)
            b.setProperty("active", i == self.active_tab)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self._tab_click(i))
            self.tab_row.addWidget(b)
        plus = QPushButton("+")
        plus.setObjectName("tab")
        plus.setAttribute(Qt.WA_StyledBackground, True)
        plus.clicked.connect(lambda: self.new_tab(self.tabs[self.active_tab]["loc"]))
        self.tab_row.addWidget(plus)
        self.tab_row.addStretch(1)

    def _tab_click(self, i):
        # clicking the × area of active tab closes it (right third)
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
            tab["fwd"].append(tab["loc"])
            tab["loc"] = tab["back"].pop()
            self._render_tabs(); self._load_loc()

    def go_forward(self):
        tab = self.tabs[self.active_tab]
        if tab["fwd"]:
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

    def _load_loc(self):
        loc = self.tabs[self.active_tab]["loc"]
        self.zip_browse = None
        if loc[0] == "folder":
            self.entries = self._read_folder(loc[1])
            crumb = loc[1].replace(self.home, "হোম")
            self.crumb.setText("  ›  ".join(crumb.replace("\\", "/").split("/")))
        elif loc[0] == "zip":
            self.zip_browse = core.ZipBrowse(loc[1])
            self.entries = self.zip_browse.children(loc[2])
            self.crumb.setText(os.path.basename(loc[1]) + "  ›  " +
                               loc[2].replace("/", "  ›  "))
        elif loc[0] == "smart":
            kind = loc[1]
            if kind == "big":
                self.entries = self.db.largest()
                self.crumb.setText("স্মার্ট টুলস  ›  বড় ফাইল (সবচেয়ে বড় আগে)")
            elif kind == "old":
                self.entries = self.db.oldest()
                self.crumb.setText("স্মার্ট টুলস  ›  ১৮০ দিনের বেশি পুরনো")
            elif kind == "disk":
                self.entries = self.db.largest_folders()
                self.crumb.setText("স্মার্ট টুলস  ›  ডিস্ক অ্যানালাইসিস (বড় ফোল্ডার)")
            elif kind == "dup":
                self.entries = getattr(self, "dup_entries", [])
                self.crumb.setText("স্মার্ট টুলস  ›  ডুপ্লিকেট ফাইল")
        self._sort_entries()
        self._render_entries()
        for path, btn in self.side_buttons.items():
            btn.setProperty("active", loc[0] == "folder" and loc[1] == path)
            btn.style().unpolish(btn); btn.style().polish(btn)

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

    def _sort_by(self, col):
        keys = {1: "name", 2: "size", 3: "mtime", 4: "type"}
        if col not in keys:
            return
        if self.sort_key == keys[col]:
            self.sort_rev = not self.sort_rev
        else:
            self.sort_key, self.sort_rev = keys[col], False
        self._sort_entries()
        self._render_entries()

    def _sort_entries(self):
        key = {"name": lambda e: e.name.lower(), "size": lambda e: e.size,
               "mtime": lambda e: e.mtime, "type": lambda e: e.ext}[self.sort_key]
        self.entries.sort(key=lambda e: (not e.is_dir, key(e)),
                          reverse=self.sort_rev)

    def _type_label(self, e):
        if e.is_dir:
            return "ফোল্ডার"
        return core.EXT_CATEGORY.get(e.ext, e.ext[1:].upper() or "ফাইল")

    def _render_entries(self):
        self.table.setRowCount(len(self.entries))
        for r, e in enumerate(self.entries):
            chk = QTableWidgetItem()
            chk.setCheckState(Qt.Unchecked)
            chk.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            self.table.setItem(r, 0, chk)
            name = QTableWidgetItem(tile_icon(e), e.name)
            name.setFont(ui_font(11, bold=False))
            self.table.setItem(r, 1, name)
            self.table.setItem(r, 2, QTableWidgetItem(
                "—" if e.is_dir else core.fmt_size(e.size)))
            self.table.setItem(r, 3, QTableWidgetItem(core.fmt_date(e.mtime)))
            self.table.setItem(r, 4, QTableWidgetItem(self._type_label(e)))
            self.table.setRowHeight(r, 46)
        self.grid.clear()
        for e in self.entries:
            item = QListWidgetItem(tile_icon(e, 52), e.name)
            item.setTextAlignment(Qt.AlignCenter)
            self.grid.addItem(item)
        self.selection_text.setText(f"{len(self.entries)}টি আইটেম")
        self._update_preview(None)

    def toggle_view(self):
        self.view_mode = "grid" if self.view_mode == "list" else "list"
        self.table.setVisible(self.view_mode == "list")
        self.grid.setVisible(self.view_mode == "grid")

    def selected_entries(self):
        rows = set()
        if self.view_mode == "list":
            for idx in self.table.selectionModel().selectedRows():
                rows.add(idx.row())
            for r in range(self.table.rowCount()):
                item = self.table.item(r, 0)
                if item and item.checkState() == Qt.Checked:
                    rows.add(r)
        else:
            for idx in self.grid.selectionModel().selectedIndexes():
                rows.add(idx.row())
        return [self.entries[r] for r in sorted(rows) if r < len(self.entries)]

    def _on_selection(self):
        sel = self.selected_entries()
        if sel:
            total = sum(e.size for e in sel)
            self.selection_text.setText(
                f"{len(sel)}টি নির্বাচিত · {core.fmt_size(total)}")
            self._update_preview(sel[0])
        else:
            self.selection_text.setText(f"{len(self.entries)}টি আইটেম")
            self._update_preview(None)

    # --------------------------------------------------------------- preview
    def _update_preview(self, entry):
        if entry is None:
            self.preview_area.setPixmap(QPixmap())
            self.preview_area.setText("কিছু নির্বাচন করুন")
            self.preview_name.setText("")
            self.preview_details.setText("")
            return
        self.preview_name.setText(entry.name)
        loc = self.tabs[self.active_tab]["loc"]
        where = (os.path.basename(loc[1]) if loc[0] == "zip"
                 else os.path.dirname(entry.path))
        lines = [f"সাইজ:  {'—' if entry.is_dir else core.fmt_size(entry.size)}",
                 f"অবস্থান:  {where}",
                 f"শেষ বদল:  {core.fmt_date(entry.mtime)}"]
        if not entry.is_dir and loc[0] != "zip":
            dup = self.db.same_name_size_count(entry.name, entry.size, entry.path)
            if dup:
                lines.append(f"ডুপ্লিকেট:  আরও {dup}টি কপি আছে")
        self.preview_details.setText("\n".join(lines))
        self.preview_area.setPixmap(QPixmap())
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
                self.preview_area.setText("")
                self.preview_area.setPixmap(pm.scaled(
                    290, 190, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                return
        if entry.ext in TEXT_EXTS:
            try:
                if loc[0] == "zip" and self.zip_browse:
                    text = self.zip_browse.read(entry.path, 4096).decode(
                        "utf-8", "replace")
                else:
                    with open(entry.path, encoding="utf-8", errors="replace") as fh:
                        text = fh.read(4096)
                self.preview_area.setText(text[:600])
                self.preview_area.setAlignment(Qt.AlignLeft | Qt.AlignTop)
                return
            except OSError:
                pass
        self.preview_area.setAlignment(Qt.AlignCenter)
        self.preview_area.setText("ফোল্ডার" if entry.is_dir
                                  else self._type_label(entry))

    # ------------------------------------------------------------------ open
    def open_entry(self, row):
        if row >= len(self.entries):
            return
        e = self.entries[row]
        loc = self.tabs[self.active_tab]["loc"]
        if loc[0] == "zip":
            if e.is_dir:
                self.navigate(("zip", loc[1], e.path))
            else:
                self._update_preview(e)
            return
        if e.is_dir:
            self.navigate(("folder", e.path))
        elif e.ext == ".zip":
            self.navigate(("zip", e.path, ""))     # browse inside, never external
        else:
            self._open_external(e.path)

    def open_selected(self):
        sel = self.selected_entries()
        if sel:
            self.open_entry(self.entries.index(sel[0]))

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
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", path])
        else:
            self.navigate(("folder", os.path.dirname(path)))

    # ------------------------------------------------------------------- ops
    def _current_folder(self):
        loc = self.tabs[self.active_tab]["loc"]
        return loc[1] if loc[0] == "folder" else None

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
            f"{len(sel)}টি {'কাট' if cut else 'কপি'} করা হয়েছে")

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
            self._load_loc()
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
            self.selection_text.setText(f"{len(out)}টি কপি করা হয়েছে (ZIP থেকে)")
        elif out:
            self.navigate(("folder", dest))

    def undo(self):
        if self.undo_stack:
            core.undo_moves(self.undo_stack.pop())
            self._load_loc()

    def _context_menu(self, pos):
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
        menu.exec(self.table.viewport().mapToGlobal(pos))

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
            f"ডুপ্লিকেট: {len(groups)} গ্রুপ · অপচয় {core.fmt_size(waste)}")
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
                item.widget().deleteLater()
        for path in self._favorites():
            b = QPushButton("★  " + (os.path.basename(path) or path))
            b.setObjectName("side")
            b.clicked.connect(lambda _=False, p=path: self.navigate(("folder", p)))
            self.fav_layout.addWidget(b)

    # ----------------------------------------------------------------- search
    def _build_search_overlay(self):
        self.overlay = card(self)
        self.overlay.hide()
        lay = QVBoxLayout(self.overlay)
        lay.setContentsMargins(18, 14, 14, 12)
        self.search_info = QLabel("")
        self.search_info.setObjectName("section")
        lay.addWidget(self.search_info)
        filters = QHBoxLayout()
        self.filter_btns = {}
        for key, label in (("all", "সব"), ("doc", "ডকুমেন্ট"), ("image", "ছবি"),
                           ("video", "ভিডিও"), ("today", "আজকের")):
            b = pill(label, primary=(key == "all"))
            b.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self.filter_btns[key] = b
            filters.addWidget(b)
        filters.addStretch(1)
        lay.addLayout(filters)
        self.results = QListWidget()
        self.results.itemDoubleClicked.connect(lambda _: self._open_result())
        lay.addWidget(self.results)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(70)
        self.search_timer.timeout.connect(self._do_search)

    def _set_filter(self, key):
        self.search_filter = key
        for k, b in self.filter_btns.items():
            b.setObjectName("pillPrimary" if k == key else "pill")
            b.style().unpolish(b); b.style().polish(b)
        self._do_search()

    def _on_search_text(self, text):
        if text.strip():
            self.search_timer.start()
        else:
            self.overlay.hide()
            self.search_badge.setText("Ctrl + K")

    def _do_search(self):
        query = self.search_box.text().strip()
        if not query:
            self.overlay.hide()
            return
        started = time.perf_counter()
        results, total = self.db.search(query, self.search_filter)
        elapsed_ms = (time.perf_counter() - started) * 1000
        self.search_badge.setText(f"{elapsed_ms:.0f} ms")
        self.search_info.setText(
            f"সাথে সাথে রেজাল্ট — পুরো পিসিতে {total}টি মিলেছে")
        self.results.clear()
        self.search_results = results
        for e in results:
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 58))
            self.results.addItem(item)
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(8, 4, 8, 4)
            icon = QLabel()
            icon.setPixmap(tile_icon(e, 40).pixmap(40, 40))
            rl.addWidget(icon)
            texts = QVBoxLayout()
            name_lab = QLabel(self._highlight(e.name, query))
            name_lab.setFont(ui_font(12))
            meta = QLabel(f"{os.path.dirname(e.path)} · "
                          f"{core.fmt_size(e.size)} · {core.fmt_date(e.mtime)}")
            meta.setStyleSheet(f"color:{GREY};font-size:12px;")
            texts.addWidget(name_lab)
            texts.addWidget(meta)
            rl.addLayout(texts, 1)
            self.results.setItemWidget(item, row)
        if results:
            self.results.setCurrentRow(0)
        # position under search pill
        pos = self.search_pill.mapTo(self, QPoint(0, self.search_pill.height() + 8))
        self.overlay.setGeometry(pos.x(), pos.y(),
                                 self.search_pill.width() + 90, 520)
        self.overlay.show()
        self.overlay.raise_()

    def _highlight(self, name, query):
        i = name.lower().find(query.lower())
        if i < 0:
            return name
        return (f"{name[:i]}<b><font color='{GREEN_D}'>"
                f"{name[i:i + len(query)]}</font></b>{name[i + len(query):]}")

    def _open_result(self):
        row = self.results.currentRow()
        if row < 0 or row >= len(getattr(self, "search_results", [])):
            return
        e = self.search_results[row]
        self.overlay.hide()
        self.search_box.clear()
        if e.is_dir:
            self.navigate(("folder", e.path))
        elif e.ext == ".zip":
            self.navigate(("zip", e.path, ""))
        else:
            self.navigate(("folder", os.path.dirname(e.path)))

    # ----------------------------------------------------------------- index
    def _start_indexing(self):
        total = self.db.count()
        if total:
            self.status_dot.setStyleSheet(f"color:{GREEN};")
            self.status_text.setText(
                f"ইনডেক্স তৈরি ✓ {total:,}টি ফাইল · সার্চ সাথে সাথে")
            self.index_bar.hide()
        roots = [self.home] if os.environ.get("FMQT_HOME") else core.fixed_drives()
        self.worker = IndexWorker(self.db.db_path, roots)
        self.worker.progress.connect(self._index_progress)
        self.worker.finished_all.connect(self._index_done)
        self.worker.start()

    def _index_progress(self, found, seconds, root):
        self.index_bar.show()
        self.status_dot.setStyleSheet(f"color:{AMBER};")
        self.status_text.setText(
            f"ইনডেক্স তৈরি হচ্ছে… {found:,}টি ফাইল পাওয়া গেছে · "
            f"{seconds:.0f} সেকেন্ড ({root})")

    def _index_done(self, total):
        self.index_bar.hide()
        self.status_dot.setStyleSheet(f"color:{GREEN};")
        self.status_text.setText(
            f"ইনডেক্স তৈরি ✓ {total:,}টি ফাইল · সার্চ সাথে সাথে")

    def _start_watcher(self):
        self.watcher = QFileSystemWatcher(self)
        for path in [self.home] + core.fixed_drives():
            if os.path.isdir(path):
                self.watcher.addPath(path)
        self.watcher.directoryChanged.connect(
            lambda p: threading.Thread(
                target=self.db.refresh_dir, args=(p,), daemon=True).start())

    # ---------------------------------------------------------------- events
    def eventFilter(self, obj, event):
        if obj is self.search_box and event.type() == QEvent.FocusIn:
            self.search_pill.setProperty("focus", True)
            self.search_pill.style().unpolish(self.search_pill)
            self.search_pill.style().polish(self.search_pill)
        if obj is self.search_box and event.type() == QEvent.FocusOut:
            self.search_pill.setProperty("focus", False)
            self.search_pill.style().unpolish(self.search_pill)
            self.search_pill.style().polish(self.search_pill)
            QTimer.singleShot(180, self.overlay.hide)
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        key, mods = event.key(), event.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        if ctrl and key == Qt.Key_K:
            self.search_box.setFocus()
            self.search_box.selectAll()
        elif ctrl and key == Qt.Key_T:
            self.new_tab(self.tabs[self.active_tab]["loc"])
        elif ctrl and key == Qt.Key_W:
            self.close_tab()
        elif ctrl and key == Qt.Key_C:
            self.clipboard_op()
        elif ctrl and key == Qt.Key_X:
            self.clipboard_op(cut=True)
        elif ctrl and key == Qt.Key_V:
            self.paste()
        elif ctrl and key == Qt.Key_A:
            self.table.selectAll() if self.view_mode == "list" \
                else self.grid.selectAll()
        elif ctrl and key == Qt.Key_Z:
            self.undo()
        elif key == Qt.Key_Delete:
            self.delete_selected()
        elif key == Qt.Key_F2:
            self.rename_selected()
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            if self.overlay.isVisible():
                self._open_result()
            else:
                self.open_selected()
        elif key == Qt.Key_Escape:
            self.overlay.hide()
        elif key == Qt.Key_Backspace and \
                not isinstance(self.focusWidget(), QLineEdit):
            self.go_up()
        elif key == Qt.Key_Down and self.overlay.isVisible():
            self.results.setCurrentRow(
                min(self.results.currentRow() + 1, self.results.count() - 1))
        elif key == Qt.Key_Up and self.overlay.isVisible():
            self.results.setCurrentRow(max(self.results.currentRow() - 1, 0))
        else:
            super().keyPressEvent(event)

    # borderless drag + edge resize
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            edge = self._edge_at(pos)
            if edge:
                self._resize_edge = edge
                self._drag_pos = event.globalPosition().toPoint()
                self._start_geo = self.geometry()
            elif pos.y() < 110:
                self._drag_pos = event.globalPosition().toPoint() - \
                    self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        if self._resize_edge and event.buttons() & Qt.LeftButton:
            delta = event.globalPosition().toPoint() - self._drag_pos
            geo = self._start_geo
            x, y, w, h = geo.x(), geo.y(), geo.width(), geo.height()
            if "r" in self._resize_edge:
                w = max(self.minimumWidth(), w + delta.x())
            if "b" in self._resize_edge:
                h = max(self.minimumHeight(), h + delta.y())
            if "l" in self._resize_edge:
                nw = max(self.minimumWidth(), w - delta.x())
                x += w - nw; w = nw
            if "t" in self._resize_edge:
                nh = max(self.minimumHeight(), h - delta.y())
                y += h - nh; h = nh
            self.setGeometry(x, y, w, h)
        elif self._drag_pos is not None and event.buttons() & Qt.LeftButton \
                and not self.isMaximized():
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        else:
            edge = self._edge_at(pos)
            cursors = {"l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
                       "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
                       "tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor,
                       "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor}
            self.setCursor(cursors.get(edge, Qt.ArrowCursor))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        self._resize_edge = None
        super().mouseReleaseEvent(event)

    def _edge_at(self, pos):
        m, w, h = 8, self.width(), self.height()
        edge = ""
        if pos.y() < m:
            edge += "t"
        elif pos.y() > h - m:
            edge += "b"
        if pos.x() < m:
            edge += "l"
        elif pos.x() > w - m:
            edge += "r"
        return edge or None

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
        self.db.close()          # index already persisted incrementally
        super().closeEvent(event)


def run(argv):
    app = QApplication(argv)
    load_fonts()
    app.setStyleSheet(QSS)
    app.setFont(ui_font(11))
    win = ManagerWindow()
    win.show()
    shot = next((a.split("=", 1)[1] for a in argv
                 if a.startswith("--screenshot=")), None)
    if shot:
        query = next((a.split("=", 1)[1] for a in argv
                      if a.startswith("--search=")), None)

        def grab():
            if query:
                win.search_box.setText(query)
                win._do_search()
            QTimer.singleShot(400, lambda: (
                win.grab().save(shot), app.quit()))
        QTimer.singleShot(900, grab)
    return app.exec()
