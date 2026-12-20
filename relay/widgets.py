from PySide6.QtCore import (
    QAbstractTableModel,
    QCollator,
    QModelIndex,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
    QUrl,
)
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QStyledItemDelegate,
    QVBoxLayout,
)

from .art import ACCENT, DIM, GREEN, INK, RED, icon
from .engine import Settings
from .media import ext, kind

CSS = """
QWidget { background: transparent; color: #e9e9ef; font-family: 'Segoe UI'; font-size:14px; }
QWidget#window, QDialog { background:#111216; }
QLabel#brand { font-size:24px; font-weight:700; letter-spacing:-0.7px; }
QLabel#subtitle { color:#999da9; font-size:14px; }
QLabel#title { font-size:17px; font-weight:600; }
QLabel#label { font-size:13px; font-weight:600; color:#d1d2db; }
QLabel#muted { color:#a0a3b1; font-size:13px; }
QLabel#badge { color:#b9afee; font-size:12px; font-weight:600; background:#2b283d; padding:2px 8px; border-radius:9px; }
QFrame#card { background:#191a20; border:1px solid #2d2f38; border-radius:14px; }
QFrame#list { background:#16171c; border:1px solid #2b2d35; border-radius:12px; }
QFrame#rule { background:#2b2c34; }
QFrame#input { background:#101116; border:1px solid #393b47; border-radius:8px; }
QFrame#input[active="true"] {border:1px solid #a490ff; }
QLineEdit { border:0; padding:2px; font-size:14px; color:#f0f0f4; selection-background-color:#5d50af; }
QLineEdit:disabled { color:#999ba7; }
QPushButton { background:#262830; border:1px solid #3b3d48; color:#e7e8ef; padding:0 14px; border-radius:8px; font-size:13px; font-weight:600; }
QPushButton:hover { background:#333540; border-color:#515360; }
QPushButton:pressed { background:#202129; }
QPushButton:disabled { color:#737886; border-color:#30323a; background:#202128; }
QPushButton:focus { border-color:#ada0fa; }
QPushButton#ghost { background:transparent; border:1px solid transparent; padding:0 9px; color:#b6b9c7; }
QPushButton#ghost:hover, QPushButton#ghost:focus { color:white; background:#25262d; }
QPushButton#ghost:disabled {color:#707382; }
QPushButton#paste { background:#25262e; border-color:#353640; border-radius:6px; font-size:13px; padding:0 10px; }
QPushButton#paste:hover {background:#363740;}
QPushButton#primary { background:#ac98ff; border:none; color:#1a162b; font-weight:700; font-size:14px; }
QPushButton#primary:hover { background:#bdadff; }
QPushButton#primary:pressed { background:#9a84fa; }
QPushButton#stop { background:#39242b; color:#ff9b9f; border-color:#69404a; }
QPushButton#stop:hover { background:#512e37; }
QPushButton#selected:checked { color:#cabfff; background:#312c4b; border-color:#9d89f7; }
QSlider::groove:horizontal { background:#343540; height:5px; border-radius:2px; }
QSlider::sub-page:horizontal { background:#aa98ff; border-radius:2px; }
QSlider::handle:horizontal { background:#b5a4ff; width:15px; margin:-5px 0; border-radius:7px; }
QTableView, QTableCornerButton::section { gridline-color:transparent; outline:0; border:none; background:#16171c; selection-background-color:#262538; }
QTableView::item { border-bottom:1px solid #282933; padding:0 9px; font-size:13px; }
QTableView::item:hover { background:#1f2028; }
QHeaderView { background:#1c1d24; border:0; }
QHeaderView::section { background:#1c1d24; color:#a4a7b6; border:0; border-bottom:1px solid #2b2c35; border-right:1px solid #30313b; padding:8px 12px; font-size:12px; font-weight:600; }
QHeaderView::section:last { border-right:0; }
QHeaderView::section:hover { background:#282935; color:#e9e9ef; }
QScrollBar:vertical { background:#16171c; width:11px; }
QScrollBar::handle:vertical { background:#3f414e; border-radius:4px; min-height:30px; margin:2px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QToolTip { background:#2c2d36; color:#efeff5; border:1px solid #464956; padding:5px; }
"""


def label(text, style="muted"):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(style)
    return widget


def layout(parent=None, horizontal=False, gap=8, pad=0):
    box = (QHBoxLayout if horizontal else QVBoxLayout)(parent)
    box.setContentsMargins(pad, pad, pad, pad)
    box.setSpacing(gap)
    return box


def button(text, symbol=None, callback=None, style="", color=DIM, height=36):
    widget = QPushButton(text)
    widget.setObjectName(style)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setFixedHeight(height)
    widget.setAutoDefault(False)
    if symbol:
        widget.setIcon(icon(symbol, color))
        widget.setIconSize(QSize(17, 17))
    if callback:
        widget.clicked.connect(callback)
    return widget


def rule():
    line = QFrame()
    line.setObjectName("rule")
    line.setFixedHeight(1)
    return line


class Field(QLineEdit):
    def __init__(self, symbol, placeholder, paste=False):
        super().__init__()
        self.setPlaceholderText(placeholder)
        self.setMaxLength(1_000_000)
        self.box = QFrame()
        self.box.setFixedHeight(46)
        self.box.setObjectName("input")
        row = layout(self.box, True, gap=8)
        row.setContentsMargins(13, 0, 6, 0)
        mark = QLabel()
        mark.setPixmap(icon(symbol).pixmap(19, 19))
        row.addWidget(mark)
        row.addWidget(self, 1)
        self.with_paste = paste
        if paste:
            row.addWidget(button(" Paste", "paste", self.from_clipboard, "paste", DIM, 32))

    def from_clipboard(self):
        text = QApplication.clipboard().text().strip()
        if text:
            self.setText(" ".join(text.splitlines()))
        self.setFocus()

    def keyPressEvent(self, event):
        if self.with_paste and event.key() == Qt.Key_V and event.modifiers() & Qt.ControlModifier:
            self.insert(" ".join(QApplication.clipboard().text().strip().splitlines()))
            return
        super().keyPressEvent(event)

    def _active(self, value):
        self.box.setProperty("active", value)
        self.box.style().unpolish(self.box)
        self.box.style().polish(self.box)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._active(True)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._active(False)


def amount(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def progress(row):
    return min(1, row["current"] / row["total"]) if row["total"] else None


def size_bytes(row):
    return row["total"] or row["current"] or None


class Transfers(QAbstractTableModel):
    headers = ("File", "Status", "Progress", "Size")

    def __init__(self):
        super().__init__()
        self.rows = []

    def reset(self):
        self.beginResetModel()
        self.rows.clear()
        self.endResetModel()

    def put(self, index, row):
        if index == len(self.rows):
            self.beginInsertRows(QModelIndex(), index, index)
            self.rows.append(row)
            self.endInsertRows()
        else:
            self.rows[index] = row
            self.dataChanged.emit(self.index(index, 0), self.index(index, 3))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headers[section]
        if role == Qt.ToolTipRole and orientation == Qt.Horizontal:
            return "Click to sort, click again to reverse, then click to restore the original order."

    def data(self, index, role):
        row = self.rows[index.row()]
        col = index.column()
        status = row["status"]
        if role == Qt.UserRole:
            return row
        if role == Qt.DisplayRole:
            size = size_bytes(row)
            return (row["name"], status, "", amount(size) if size else "—")[col]
        if role == Qt.ToolTipRole:
            return row.get("error") or row.get("path") or row["name"]
        if role == Qt.ForegroundRole:
            if col == 1:
                return QColor({"Saved": GREEN, "Failed": RED, "Downloading": ACCENT}.get(status, DIM))
            return QColor(INK if col == 0 else DIM)
        if role == Qt.DecorationRole and col == 0:
            if status == "Failed":
                return icon("alert", RED)
            return icon("video" if kind(ext(row["name"])) == "Videos" else "photo", ACCENT)


class TransferOrder(QSortFilterProxyModel):
    """Sort the view while keeping the engine's row numbers stable."""

    def __init__(self, source, parent):
        super().__init__(parent)
        self.names = QCollator()
        self.names.setCaseSensitivity(Qt.CaseInsensitive)
        self.names.setNumericMode(True)
        self.setSourceModel(source)

    def lessThan(self, left, right):
        rows = self.sourceModel().rows
        a, b = rows[left.row()], rows[right.row()]
        if left.column() == 0:
            return self.names.compare(a["name"], b["name"]) < 0
        if left.column() == 1:
            return a["status"] < b["status"]
        value = progress if left.column() == 2 else size_bytes
        x, y = value(a), value(b)
        if x is None or y is None:
            # Qt swaps the operands for descending order. Keep unknowns last either way.
            return (x is not None) if self.sortOrder() == Qt.AscendingOrder else (y is not None)
        return x < y


class Bar(QStyledItemDelegate):
    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        row = index.data(Qt.UserRole)
        fraction = progress(row)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = option.rect.adjusted(12, 0, -12, 0)
        bar = QRectF(rect.x(), rect.center().y() - 2, rect.width() - 51, 5)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#333440"))
        painter.drawRoundedRect(bar, 2.5, 2.5)
        if fraction:
            painter.setBrush(
                QColor({"Saved": GREEN, "Failed": RED, "Skipped": DIM}.get(row["status"], ACCENT))
            )
            bar.setWidth(bar.width() * fraction)
            painter.drawRoundedRect(bar, 2.5, 2.5)
        painter.setPen(QColor(DIM))
        painter.drawText(
            rect,
            Qt.AlignRight | Qt.AlignVCenter,
            f"{int(fraction * 100)}%" if fraction is not None else "—",
        )
        painter.restore()


class Panel(QDialog):
    def __init__(self, parent, title, description):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedWidth(450)
        self.body = layout(self, gap=13, pad=24)
        self.body.addWidget(label(title, "title"))
        summary = label(description)
        summary.setWordWrap(True)
        self.body.addWidget(summary)
        self.body.addWidget(rule())

    def choices(self, title, values, current):
        self.body.addWidget(label(title, "label"))
        group = QButtonGroup(self)
        row = layout(horizontal=True)
        for i, text in enumerate(values):
            choice = button(text, style="selected")
            choice.setCheckable(True)
            choice.setChecked(text == current)
            group.addButton(choice, i)
            row.addWidget(choice, 1)
        self.body.addLayout(row)
        return group

    def slider(self, name, low, high, val):
        row = layout(horizontal=True)
        row.addWidget(label(name, "label"))
        slider = QSlider(Qt.Horizontal)
        slider.setRange(low, high)
        slider.setValue(val)
        slider.setFixedWidth(160)
        slider.setAccessibleName(name)
        number = label(str(val), "badge")
        slider.valueChanged.connect(lambda value: number.setText(str(value)))
        row.addStretch()
        row.addWidget(slider)
        row.addWidget(number)
        self.body.addLayout(row)
        return slider


def preferences(parent, settings):
    dialog = Panel(
        parent,
        "Download settings",
        "These settings apply to the next download and are saved on this computer.",
    )
    media = dialog.choices("Media type", ("All media", "Images", "Videos"), settings.mode)
    folders = dialog.choices(
        "Album folders",
        ("One per album", "Save together"),
        "One per album" if settings.album_folders else "Save together",
    )
    dialog.body.addWidget(rule())
    workers = dialog.slider("Parallel files", 1, 8, settings.workers)
    retries = dialog.slider("Retries per file", 0, 5, settings.retries)
    dialog.body.addWidget(rule())
    row = layout(horizontal=True)
    row.addStretch()
    row.addWidget(button("Cancel", callback=dialog.reject, style="ghost"))
    row.addWidget(button("Save settings", callback=dialog.accept, style="primary"))
    dialog.body.addLayout(row)
    if dialog.exec():
        return Settings(
            workers.value(), retries.value(), media.checkedButton().text(), folders.checkedId() == 0
        )
    return settings


def sites(parent):
    dialog = Panel(
        parent,
        "Supported sites",
        "Paste one link or a list of links, one per line. Relay chooses a downloader for each link.",
    )
    for name, body, link in (
        (
            "Albums and galleries",
            "Flickr, Imgur, Unsplash, Pexels, ArtStation, Pinterest, Reddit, Gofile, Cyberdrop, ImageBam, Bunkr and more.",
            "https://gdl-org.github.io/docs/supportedsites.html",
        ),
        (
            "Video pages",
            "Vimeo, YouTube and other yt-dlp sites. Use an individual video link. Some sites need a JavaScript runtime or sign-in.",
            "https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md",
        ),
        (
            "Direct files and pages",
            "Common image and video files, HLS and DASH streams, and simple pages linking directly to media.",
            None,
        ),
    ):
        row = layout(horizontal=True)
        row.addWidget(label(name, "label"))
        row.addStretch()
        if link:
            row.addWidget(
                button(
                    " Full list",
                    "external",
                    lambda _, target=link: QDesktopServices.openUrl(QUrl(target)),
                    "ghost",
                    DIM,
                    26,
                )
            )
        dialog.body.addLayout(row)
        note = label(body)
        note.setWordWrap(True)
        dialog.body.addWidget(note)
    dialog.body.addWidget(rule())
    note = label(
        "Use public links you have permission to download. Private and protected media may be unavailable."
    )
    note.setWordWrap(True)
    dialog.body.addWidget(note)
    dialog.body.addWidget(button("Close", callback=dialog.accept))
    dialog.exec()
