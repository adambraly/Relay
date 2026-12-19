"""Offline test for the finished Windows bundle. No real user preferences are read."""

import os
import subprocess
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread


def check():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from gallery_dl import extractor
    from PySide6.QtCore import Qt
    from yt_dlp.extractor import gen_extractor_classes

    from .video import ffmpeg
    from .window import Window, application

    assert len(extractor.extractors()) > 500
    assert extractor.find("https://bunkr.cr/a/example").category == "bunkr"
    assert len(gen_extractor_classes()) > 1000
    app = application()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        page = root / "page"
        page.mkdir()
        out = root / "downloads"
        window = Window(root / "config")
        window.show()
        app.processEvents()
        assert window.windowIcon().pixmap(64).save(str(page / "test.png"))
        (page / "index.html").write_text('<title>Example</title><a href="test.png">Example</a>')
        subprocess.run(
            [
                ffmpeg(),
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:size=48x48:duration=1",
                "-c:v",
                "libx264",
                "-an",
                "-f",
                "hls",
                "clip.m3u8",
            ],
            check=True,
            cwd=page,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        handler = partial(SimpleHTTPRequestHandler, directory=str(page))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/"
                window.url.setText(f"{url} {url}clip.m3u8")
                window.folder.setText(str(out))
                for expected in ("Saved", "Skipped"):
                    window.go.click()
                    deadline = time.monotonic() + 40
                    while window.batch is not None and time.monotonic() < deadline:
                        app.processEvents()
                        time.sleep(0.015)
                    rows = window.model.rows
                    assert len(rows) == 2 and all(row["status"] == expected for row in rows), rows
                assert (out / "test.png").read_bytes() == (page / "test.png").read_bytes()
                assert len(list(out.glob("*.mp4"))) == 1

                # Keep both a saved and a skipped row on screen during a retry.
                sample = (page / "test.png").read_bytes()
                (page / "new.png").write_bytes(sample)
                window.url.setText(f"{url}test.png {url}new.png {url}missing.png")
                window.table.sortByColumn(1, Qt.AscendingOrder)
                for button, expected in ((window.go, "Failed"), (window.retry, "Saved")):
                    assert button.isVisible()
                    button.click()
                    assert not window.retry.isVisible()
                    deadline = time.monotonic() + 10
                    while window.batch is not None and time.monotonic() < deadline:
                        app.processEvents()
                        time.sleep(0.015)
                    rows = window.model.rows
                    assert [row["status"] for row in rows] == ["Skipped", "Saved", expected], rows
                    visible = window.table.model()
                    assert [visible.index(i, 1).data() for i in range(3)] == [expected, "Saved", "Skipped"]
                    assert window.retry.isVisible() == (expected == "Failed")
                    if expected == "Failed":
                        assert visible.index(0, 0).data() == "missing.png"
                        (page / "missing.png").write_bytes(sample)
                assert "error" not in rows[2]
                assert (out / "missing.png").read_bytes() == sample
            finally:
                server.shutdown()
                window.close()
