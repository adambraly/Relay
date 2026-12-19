import json
import subprocess
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import requests

from relay.engine import Batch, Settings
from relay.media import clean, parse_links, web_url
from relay.sources import resolve
from relay.video import ffmpeg

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 1800
OTHER = b"\xff\xd8\xff" + b"J" * 4096


@pytest.fixture
def host(tmp_path):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_GET(self):
            path = self.path.partition("?")[0]
            runs[path] += 1
            ranges.append((path, self.headers.get("Range")))
            code = 200
            mime = "image/png"
            data = PNG
            if path == "/page":
                data = b'<title>Trip</title><a href="/one/pic.png">A</a><a href="/two/pic.png">B</a><a href="/two/pic.png">B</a>'
                mime = "text/html"
            if path == "/bad.png":
                data = b"<html>error</html>"
            if path == "/bad2.png":
                mime = "text/html"
                data = b"error"
            if path == "/one/pic.png":
                data = OTHER
            if path.startswith("/v/"):
                data = (tmp_path / Path(path).name).read_bytes()
                mime = "application/vnd.apple.mpegurl" if ".m3u8" in path else "video/mp2t"
            if path == "/error.png":
                code = 404
                data = b""
            if path == "/retry.png" and runs[path] == 1:
                code = 429
                data = b""
            start = 0
            if self.headers.get("Range") and "ignore" not in path:
                start = int(self.headers["Range"].split("=")[1].rstrip("-"))
                code = 206
            self.send_response(code)
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
            if code == 429:
                self.send_header("Retry-After", "0")
            self.send_header("ETag", '"abc"')
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data) - start))
            self.end_headers()
            if "cut" in path and runs[path] == 1:
                self.wfile.write(data[:170000])
                self.close_connection = True
            elif path == "/slow.png" and runs[path] == 1:
                self.wfile.write(data[:140000])
                time.sleep(0.4)
                self.wfile.write(data[140000:])
            else:
                self.wfile.write(data[start:])

    runs = Counter()
    ranges = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", runs, ranges
    server.shutdown()
    server.server_close()


def run(folder, *urls, retries=0, mode="All media"):
    batch = Batch(urls, folder / "files", folder / "state.db", Settings(4, retries, mode))
    batch.run()
    return result(batch)


def result(batch):
    rows = {}
    while not batch.events.empty():
        i, row = batch.events.get()
        if i:
            rows[i] = row
    return list(rows.values())


def test_page_and_skip(host, tmp_path):
    root, requests_, _ = host
    links = [root + "/page", root + "/retry.png"]
    first = run(tmp_path, *links, retries=1)
    assert [r["status"] for r in first] == ["Saved"] * 3, first
    assert Path(first[0]["path"]).read_bytes() == OTHER
    assert Path(first[0]["path"]).suffix == ".jpg"
    assert Path(first[1]["path"]).read_bytes() == PNG
    second = run(tmp_path, *links)
    assert [r["status"] for r in second] == ["Skipped"] * 3
    assert requests_["/retry.png"] == 2
    assert requests_["/one/pic.png"] == 1


def test_collisions(host, tmp_path):
    root = host[0]
    folder = tmp_path / "files"
    folder.mkdir()
    existing = folder / "photo.png"
    existing.write_bytes(b"mine")
    first = run(tmp_path, root + "/a/photo.png", root + "/b/photo.png")
    assert {r["name"] for r in first} == {"photo (1).png", "photo (2).png"}
    assert existing.read_bytes() == b"mine"
    Path(first[0]["path"]).write_bytes(b"user change")
    after = run(tmp_path, root + "/a/photo.png")[0]
    assert after["name"] == "photo (3).png"


@pytest.mark.parametrize("path", ["/cut.png", "/cutignore.png"])
def test_resume(host, tmp_path, path):
    root, _, ranges = host
    url = root + path
    assert run(tmp_path, url)[0]["status"] == "Failed"
    assert not list((tmp_path / "files").glob("*.png"))
    row = run(tmp_path, url)[0]
    assert row["status"] == "Saved", row
    assert ranges[-1] == (path, "bytes=131072-")
    assert Path(row["path"]).read_bytes() == PNG


def test_cancel(host, tmp_path):
    url = host[0] + "/slow.png"
    batch = Batch([url], tmp_path / "files", tmp_path / "state.db")
    batch.start()
    while True:
        i, row = batch.events.get(timeout=3)
        if i and row.get("status") == "Downloading":
            break
    batch.stop.set()
    batch.thread.join(3)
    assert result(batch)[-1]["status"] == "Stopped"
    assert run(tmp_path, url)[0]["status"] == "Saved"


def test_no_fake_files(host, tmp_path):
    result = run(tmp_path, *(host[0] + p for p in ("/bad.png", "/bad2.png", "/error.png")))
    assert [r["status"] for r in result] == ["Failed"] * 3
    assert "404" in result[2]["error"]
    assert not list((tmp_path / "files").glob("*.png"))


def test_retry_resumes_partial_and_leaves_saved_file_alone(host, tmp_path):
    root, runs, ranges = host
    batch = Batch([root + "/ok.png", root + "/cut.png"], tmp_path, tmp_path / "state", Settings(retries=0))
    batch.run()
    assert [r["status"] for r in result(batch)] == ["Saved", "Failed"]
    (tmp_path / "ok.png").write_bytes(b"changed after saving")
    again = batch.retry_failed()
    again.run()
    changes = result(again)
    assert len(changes) == 1 and changes[0]["status"] == "Saved"
    assert runs == {"/ok.png": 1, "/cut.png": 2}
    assert ranges[-1] == ("/cut.png", "bytes=131072-")
    assert (tmp_path / "ok.png").read_bytes() == b"changed after saving"
    assert (tmp_path / "cut.png").read_bytes() == PNG


def test_retry_renews_only_the_expired_file(host, tmp_path, monkeypatch):
    from relay import engine
    from relay.media import Media

    root, runs, _ = host
    calls = []

    def resolve_link(url, *args):
        calls.append(url)
        if url == root + "/album":
            yield Media(root + "/ok.png")
            yield Media(
                root + "/error.png", "original.png", "test", identity="file1", refresh_url=root + "/file"
            )
        elif url == root + "/file":
            yield Media(root + "/wrong.png", identity="file2")
            yield Media(root + "/fresh.png", identity="file1")

    monkeypatch.setattr(engine, "resolve", resolve_link)
    batch = Batch([root + "/album"], tmp_path, tmp_path / "state")
    batch.run()
    again = batch.retry_failed()
    again.run()
    assert result(again)[0]["status"] == "Saved"
    assert calls == [root + "/album", root + "/file"]
    assert (tmp_path / "test" / "original.png").read_bytes() == PNG
    repeat = Batch([root + "/album"], tmp_path, tmp_path / "state")
    repeat.run()
    assert [r["status"] for r in result(repeat)] == ["Skipped", "Skipped"]
    assert runs == {"/ok.png": 1, "/error.png": 1, "/fresh.png": 1}


def test_names_and_input():
    assert clean("..\\foo:bar") == "_foo_bar"
    assert clean("NUL.txt") == "_NUL.txt"
    assert parse_links("abc.com/a\nabc.com/a") == ["https://abc.com/a"]
    for url in ("file:///foo", "http://x@y.z", "ftp://foo.io", "other", "https://foo.org:bad"):
        with pytest.raises(ValueError):
            web_url(url)


def test_goonbox(monkeypatch):
    def get(self, url, **kwargs):
        page = int(url[-1])
        data = {
            "album": {"title": "Sample"},
            "pagination": {"last_page": 2},
            "images": [
                {
                    "original_url": f"https://cdn.test/{page}.jpg",
                    "encoded_id": str(page),
                    "size_bytes": 800,
                    "original_filename": "sample.jpg",
                }
            ],
        }
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(data).encode()
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    items = list(resolve("https://goonbox.cr/a/foo", threading.Event(), 1))
    assert [m.url for m in items] == ["https://cdn.test/1.jpg", "https://cdn.test/2.jpg"]
    assert all(m.headers["Referer"] == "https://goonbox.cr/" and m.folder == "Sample (foo)" for m in items)


@pytest.mark.parametrize("path", ["a/album", "f/item"])
def test_bunkr(monkeypatch, path):
    from types import SimpleNamespace

    from gallery_dl.extractor.bunkr import BunkrAlbumExtractor

    signatures = iter(("first", "second"))

    def request(self, url, **kwargs):
        if "/a/" in url:
            return SimpleNamespace(
                text="""<meta property="og:title" content="Road">
<script>window.albumFiles = [{
 id: 42,
 original:"trip.mp4",
 slug: "item",
 name: "abc.mp4",
 size:  123 ,
 timestamp: "13:05:02 02/01/2026",
}];</script>"""
            )
        return SimpleNamespace(text='<h1>trip.mp4</h1><script data-file-id="42"></script>')

    def request_json(self, url, **kwargs):
        if url.endswith("/sign"):
            assert kwargs["params"]["path"] == "/abc.mp4"
            return {"token": next(signatures), "ex": 123}
        assert kwargs["json"]["id"] == "42"
        return {"mediafiles": "https://cdn.test", "path": "/abc.mp4"}

    monkeypatch.setattr(BunkrAlbumExtractor, "request", request)
    monkeypatch.setattr(BunkrAlbumExtractor, "request_json", request_json)
    monkeypatch.setattr(BunkrAlbumExtractor, "cache", lambda *a, **k: ("", "", 0))

    def extract():
        return list(resolve("https://bunkr.cr/" + path, threading.Event(), 1))[0]

    one, two = extract(), extract()
    assert one.headers["Referer"].startswith("https://dl.bunkr.")
    assert one.url != two.url and one.identity == two.identity
    assert one.name == "trip.mp4"


def test_hls(host, tmp_path):
    subprocess.run(
        [
            ffmpeg(),
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:size=64x48:duration=2",
            "-c:v",
            "libx264",
            "-an",
            "-hls_time",
            "1",
            "-f",
            "hls",
            "demo.m3u8",
        ],
        cwd=tmp_path,
        check=True,
    )
    rows = run(tmp_path, host[0] + "/v/demo.m3u8")
    assert rows[0]["status"] == "Saved", rows
    subprocess.run(
        [ffmpeg(), "-v", "error", "-xerror", "-i", rows[0]["path"], "-f", "null", "-"], check=True
    )
