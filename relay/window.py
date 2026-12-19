import ctypes
import sys
from collections import Counter
from pathlib import Path
from queue import Empty
from time import monotonic

from PySide6.QtCore import QSettings, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHeaderView,
    QLabel,
    QMessageBox,
    QStackedWidget,
    QTableView,
    QWidget,
)

from .art import ACCENT, DIM, EMPTY, GREEN, LOGO, RED, app_icon, icon, render
from .engine import Batch, Settings
from .media import parse_links
from .widgets import (
    CSS,
    Bar,
    Field,
    TransferOrder,
    Transfers,
    amount,
    button,
    label,
    layout,
    preferences,
    sites,
)


class Window(QWidget):
    def __init__(self, data_dir=None):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("Relay · Media downloader")
        self.setWindowIcon(app_icon())
        self.resize(890, 640)
        self.setMinimumSize(700, 525)
        self.data_dir = data_dir or Path(
            QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
        )
        self.config = QSettings(str(self.data_dir / "preferences.ini"), QSettings.IniFormat)
        cfg = self.config
        self.settings = Settings(
            max(1, min(8, cfg.value("workers", 4, int))),
            max(0, min(5, cfg.value("retries", 3, int))),
            cfg.value("mode", "All media"),
            cfg.value("album_folders", True, bool),
        )
        self.batch = None
        self.failed_batch = None
        self.closing = False
        self.model = Transfers()
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.refresh)
        main = layout(self, gap=0)
        main.setContentsMargins(26, 21, 26, 15)
        top = layout(horizontal=True, gap=10)
        mark = QLabel()
        mark.setPixmap(render(LOGO, 34, 34))
        top.addWidget(mark)
        top.addWidget(label("Relay", "brand"))
        top.addSpacing(2)
        top.addWidget(label("Media downloader", "subtitle"))
        top.addStretch()
        top.addWidget(button(" Supported sites", "globe", lambda: sites(self), "ghost"))
        self.tune = button("", "settings", self.options, "ghost")
        self.tune.setToolTip("Download settings")
        self.tune.setAccessibleName("Download settings")
        self.tune.setFixedWidth(38)
        top.addWidget(self.tune)
        main.addLayout(top)
        main.addSpacing(20)

        card = QFrame()
        card.setObjectName("card")
        form = layout(card, gap=0, pad=19)
        self.url = Field("link", "Paste an album, image, or video link", True)
        self.url.setAccessibleName("Media link")
        self.url.returnPressed.connect(self.start)
        self.url.textChanged.connect(self.edited)
        self.go = button(" Download", "download", self.action, "primary", "#1a162b", 46)
        self.go.setFixedWidth(150)
        self.folder = Field("folder", "Choose a folder")
        self.folder.setAccessibleName("Save to")
        default = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        self.folder.setText(str(Path(cfg.value("folder", default))))
        self.folder.setCursorPosition(0)
        self.folder.returnPressed.connect(self.start)
        self.folder.textChanged.connect(self.edited)
        self.browse = button("Browse…", callback=self.choose, height=46)
        self.browse.setFixedWidth(150)
        for title, entry, action in (
            ("Media link", self.url, self.go),
            ("Save to", self.folder, self.browse),
        ):
            if entry is self.folder:
                form.addSpacing(15)
            form.addWidget(label(title, "label"))
            form.addSpacing(7)
            row = layout(horizontal=True, gap=12)
            row.addWidget(entry.box, 1)
            row.addWidget(action)
            form.addLayout(row)
        main.addWidget(card)
        main.addSpacing(18)

        tools = layout(horizontal=True)
        tools.addWidget(label("Transfers", "title"))
        self.count = label("0", "badge")
        tools.addWidget(self.count)
        tools.addStretch()
        self.summary = label("")
        tools.addWidget(self.summary)
        self.retry = button(" Retry failed", "retry", self.retry_failed, "ghost", ACCENT, 30)
        self.retry.setToolTip("Retry only failed rows in their original folders")
        self.resume = button(" Resume", "retry", self.start, "ghost", ACCENT, 30)
        self.resume.setToolTip("Recheck the original links and resume interrupted transfers")
        self.clear = button(" Clear", "clear", self.reset, "ghost", DIM, 30)
        self.clear.hide()
        self.retry.hide()
        self.resume.hide()
        tools.addWidget(self.resume)
        tools.addWidget(self.retry)
        tools.addWidget(self.clear)
        main.addLayout(tools)
        main.addSpacing(12)

        panel = QFrame()
        panel.setObjectName("list")
        self.stack = QStackedWidget()
        layout(panel, pad=3).addWidget(self.stack)
        placeholder = QWidget()
        empty = layout(placeholder, gap=6)
        empty.addStretch()
        graphic = QLabel()
        graphic.setPixmap(render(EMPTY, 136, 84))
        for w in (
            graphic,
            label("Ready to download", "title"),
            label("Paste a link above and press Enter to start."),
        ):
            empty.addWidget(w, 0, Qt.AlignHCenter)
        empty.addStretch()
        self.stack.addWidget(placeholder)
        self.table = QTableView()
        self.table.setModel(TransferOrder(self.model, self.table))
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        header = self.table.horizontalHeader()
        header.setSortIndicator(-1, Qt.AscendingOrder)
        header.setSortIndicatorClearable(True)
        header.setHighlightSections(False)
        header.viewport().setCursor(Qt.PointingHandCursor)
        self.table.setSortingEnabled(True)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.Fixed)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.resizeSection(1, 130)
        header.resizeSection(2, 180)
        header.resizeSection(3, 108)
        self.table.setItemDelegateForColumn(2, Bar(self.table))
        self.table.doubleClicked.connect(self.details)
        self.stack.addWidget(self.table)
        main.addWidget(panel, 1)
        main.addSpacing(10)
        bottom = layout(horizontal=True, gap=8)
        self.dot = label("●")
        self.status = label("Ready")
        bottom.addWidget(self.dot)
        bottom.addWidget(self.status, 1)
        self.speed = label("")
        bottom.addWidget(self.speed)
        bottom.addSpacing(4)
        bottom.addWidget(button(" Open folder", "open", lambda: self.open(), "ghost"))
        main.addLayout(bottom)
        self.message("Ready")
        self.url.setFocus()
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.focus_link)
        if sys.platform == "win32" and QApplication.platformName() == "windows":
            flag = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(int(self.winId())), 20, ctypes.byref(flag), 4
            )

    def message(self, text, color=GREEN):
        self.dot.setStyleSheet(f"color:{color};font-size:11px")
        self.status.setToolTip(text)
        self.status.setMinimumWidth(0)
        self.status.setText(
            self.status.fontMetrics().elidedText(text, Qt.ElideRight, max(260, self.width() - 345))
        )

    def edited(self):
        if not self.batch:
            self.failed_batch = None
            self.retry.hide()
            self.resume.hide()
            self.message("Ready")

    def focus_link(self):
        self.url.setFocus()
        self.url.selectAll()

    def choose(self):
        selected = QFileDialog.getExistingDirectory(self, "Save to", self.folder.text())
        if selected:
            self.folder.setText(str(Path(selected)))
            self.folder.setCursorPosition(0)

    def options(self):
        self.settings = preferences(self, self.settings)
        for name, value in vars(self.settings).items():
            self.config.setValue(name, value)
        self.config.sync()

    def details(self, index):
        row = index.data(Qt.UserRole)
        if row.get("error"):
            dialog = QMessageBox(self)
            dialog.setWindowTitle("Download failed")
            dialog.setTextFormat(Qt.PlainText)
            dialog.setText(row["name"])
            dialog.setInformativeText(row["error"])
            dialog.exec()
        elif row.get("path"):
            self.open(Path(row["path"]).parent)

    def open(self, folder=None):
        if not self.folder.text().strip():
            self.message("Choose a destination first.", RED)
            return
        target = folder or Path(self.folder.text().strip()).expanduser()
        if not target.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve()))):
            self.message("Folder unavailable. New folders are created when the download starts.", RED)

    def reset(self):
        self.failed_batch = None
        self.model.reset()
        self.count.setText("0")
        self.summary.clear()
        self.stack.setCurrentIndex(0)
        self.clear.hide()
        self.retry.hide()
        self.resume.hide()
        self.message("Ready")
        self.focus_link()

    def busy(self, enabled):
        for control in (self.url.box, self.folder.box, self.browse):
            control.setEnabled(not enabled)
        self.go.setEnabled(True)
        self.go.setText(" Stop" if enabled else " Download")
        self.go.setObjectName("stop" if enabled else "primary")
        self.go.setIcon(icon("stop", RED) if enabled else icon("download", "#1a162b"))
        self.go.style().unpolish(self.go)
        self.go.style().polish(self.go)

    def action(self):
        if self.batch:
            self.batch.stop.set()
            self.go.setEnabled(False)
            self.message("Stopping… Partial files will be kept.", ACCENT)
        else:
            self.start()

    def start(self):
        if self.batch:
            return
        try:
            urls = parse_links(self.url.text())
            folder = self.folder.text().strip().strip('"')
            if not folder or not Path(folder).expanduser().is_absolute():
                raise ValueError("Choose a folder or enter its full path.")
            batch = Batch(urls, folder, self.data_dir / "transfers.sqlite", self.settings)
        except (ValueError, OSError, RuntimeError) as exc:
            self.message(str(exc), RED)
            return
        self.reset()
        self.config.setValue("folder", str(batch.root))
        self.config.sync()
        self.begin(batch, "Reading links…")

    def retry_failed(self):
        if self.batch or not self.failed_batch:
            return
        batch = self.failed_batch.retry_failed(self.settings)
        self.failed_batch = None
        self.retry.hide()
        self.resume.hide()
        self.clear.hide()
        self.begin(batch, "Retrying failed transfers…")

    def begin(self, batch, message):
        self.batch = batch
        self.busy(True)
        self.stack.setCurrentIndex(1)
        self.received = 0
        self.last = monotonic()
        self.listing = ""
        self.message(message, ACCENT)
        self.batch.start()
        self.timer.start()

    def refresh(self):
        end = None
        if self.batch is None:
            return
        for _ in range(1000):
            try:
                i, row = self.batch.events.get_nowait()
            except Empty:
                break
            if i:
                self.received += row.pop("delta", 0)
                self.model.put(i - 1, row)
            elif "listing" in row:
                self.listing = row["listing"]
            elif row.get("done"):
                end = row
                break
        rows = self.model.rows
        self.count.setText(str(len(rows)))
        stats = Counter(row["status"] for row in rows)
        self.summary.setText(
            "   ·   ".join(
                f"{stats[s]} {s.lower()}"
                for s in ("Saved", "Skipped", "Filtered", "Stopped", "Failed")
                if stats[s]
            )
        )
        now = monotonic()
        if now - self.last > 0.8:
            self.speed.setText(amount(self.received / (now - self.last)) + "/s" if self.received else "")
            self.received = 0
            self.last = now
        if end:
            self.timer.stop()
            if self.batch.failed_files or self.batch.failed_links:
                self.failed_batch = self.batch
                self.retry.show()
            self.batch = None
            self.busy(False)
            self.speed.clear()
            self.clear.show()
            if end["stopped"] or stats["Stopped"]:
                self.message("Stopped. Download again to resume.", ACCENT)
                if not self.failed_batch:
                    self.resume.show()
            elif stats["Failed"]:
                error = next(row["error"] for row in rows if row["status"] == "Failed")
                self.message(error, RED)
            else:
                self.message("Finished")
            self.focus_link()
            if self.closing:
                self.close()
        elif not self.batch.stop.is_set():
            status = f"Reading {self.listing}…" if self.listing else "Downloading…"
            if stats["Processing"]:
                status = "Processing video…"
            elif stats["Resolving"]:
                status = "Resolving video…"
            self.message(status, ACCENT)

    def closeEvent(self, event):
        if self.batch:
            self.closing = True
            self.action()
            event.ignore()
        else:
            event.accept()


def application():
    app = QApplication(sys.argv)
    app.setApplicationName("Relay")
    app.setStyle("Fusion")
    app.setStyleSheet(CSS)
    return app
