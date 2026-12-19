"""Exercise the same headers and view indexes as the desktop application."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from relay.window import Window, application


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or application()
    widget = Window(tmp_path)
    widget.stack.setCurrentIndex(1)
    for i, (name, status, current, total) in enumerate(
        [
            ("Photo 10.png", "Saved", 900_000, 900_000),
            ("unknown.mp4", "Queued", 0, 0),
            ("photo 2.png", "Downloading", 1_000_000, 5_000_000_000),
            ("Alpine.jpg", "Failed", 0, 3_000_000),
        ]
    ):
        path = tmp_path / str(i) / name
        widget.model.put(i, dict(name=name, status=status, current=current, total=total, path=str(path)))
    widget.show()
    app.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    app.processEvents()


def click(window, column):
    header = window.table.horizontalHeader()
    point = QPoint(header.sectionViewportPosition(column) + 24, header.height() // 2)
    QTest.mouseClick(header.viewport(), Qt.LeftButton, Qt.NoModifier, point)
    QApplication.processEvents()


def order(window):
    view = window.table.model()
    return [view.mapToSource(view.index(i, 0)).row() for i in range(view.rowCount())]


@pytest.mark.parametrize(
    "column,ascending,descending",
    [
        (0, [3, 2, 0, 1], [1, 0, 2, 3]),
        (1, [2, 3, 1, 0], [0, 1, 3, 2]),
        (2, [3, 2, 0, 1], [0, 2, 3, 1]),
        (3, [0, 3, 2, 1], [2, 3, 0, 1]),
    ],
)
def test_header_cycle(window, column, ascending, descending):
    original = window.model.rows.copy()
    assert order(window) == [0, 1, 2, 3]
    for expected in (ascending, descending, [0, 1, 2, 3]):
        click(window, column)
        assert order(window) == expected
        assert window.model.rows == original


def test_sorted_selection_and_progress_follow_source_row(window, monkeypatch, tmp_path):
    click(window, 2)
    window.table.selectRow(0)
    updated = dict(window.model.rows[3], status="Downloading", current=2_100_000)
    window.model.put(3, updated)
    window.model.put(4, dict(name="Late.jpg", status="Downloading", current=1, total=2))
    QApplication.processEvents()
    assert order(window) == [2, 4, 3, 0, 1]
    selected = window.table.selectionModel().selectedRows(2)
    assert len(selected) == 1 and selected[0].row() == 2
    assert selected[0].data(Qt.UserRole) == updated
    opened = []
    monkeypatch.setattr(window, "open", opened.append)
    window.table.doubleClicked.emit(selected[0])
    assert opened == [tmp_path / "3"]
    click(window, 1)
    assert window.table.model().sortColumn() == 1
    assert window.table.model().sortOrder() == Qt.AscendingOrder
    window.model.put(1, dict(window.model.rows[1], status="Connecting"))
    assert order(window)[0] == 1
    window.reset()
    assert order(window) == []
