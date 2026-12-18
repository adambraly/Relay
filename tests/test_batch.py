"""Verify transfer scheduling, folder scope and link selection without remote downloads."""

import threading

import pytest

from relay import engine, sources
from relay.media import Media
from relay.storage import destination


def test_parallel_downloads_start_before_listing_finishes(tmp_path, monkeypatch):
    arrived = threading.Barrier(5, timeout=5)
    release = threading.Event()
    active = set()
    observed = []

    def listing(*args):
        for i in range(4):
            yield Media(f"https://example.org/{i}.jpg")
        arrived.wait()
        observed.append(len(active))
        release.set()
        yield Media("https://example.org/4.jpg")

    def transfer(self, item, *args):
        if not release.is_set():
            active.add(item.name)
            arrived.wait()
            release.wait(5)
            active.remove(item.name)

    monkeypatch.setattr(engine, "resolve", listing)
    monkeypatch.setattr(engine.Batch, "transfer", transfer)
    batch = engine.Batch(["https://example.org/album"], tmp_path, tmp_path / "state")
    batch.run()
    assert observed == [4] and batch.rows == 5


def test_mixed_html():
    page = sources.Page("https://example.org/path/")
    page.feed("""<base href="/gallery/"><title>Demo</title>
      <a href="large.jpg"><img src="preview.jpg"></a>
      <img srcset="tiny.png 60w, high.png 1200w">
      <img src="data:image/png;base64,xxx">
      <audio><source src="audio.m4a"></audio>
      <video><source src="clip.mp4"></video>""")
    assert list(page.links) == [
        "https://example.org/gallery/large.jpg",
        "https://example.org/gallery/clip.mp4",
    ]
    assert list(page.images) == ["https://example.org/gallery/high.png"]


def test_unsafe_paths(tmp_path):
    assert destination(tmp_path, "../../album").parent == tmp_path
    assert destination(tmp_path, "NUL").name == "_NUL"


@pytest.mark.parametrize(
    "mode,expected", [("Videos", ["1.mp4"]), ("Images", ["2.jpeg"]), ("All media", ["1.mp4", "2.jpeg"])]
)
def test_filter_and_duplicates(tmp_path, monkeypatch, mode, expected):
    def listing(*args):
        yield from (
            Media(f"https://example.org/{name}", folder="album")
            for name in ("1.mp4", "2.jpeg", "2.jpeg", "3.exe", "4.zip")
        )

    monkeypatch.setattr(engine, "resolve", listing)
    accepted = []

    def transfer(self, item, folder, *args):
        accepted.append((item.name, folder))

    monkeypatch.setattr(engine.Batch, "transfer", transfer)
    batch = engine.Batch(
        ["https://example.org/album"],
        tmp_path,
        tmp_path / "state",
        engine.Settings(mode=mode, album_folders=False),
    )
    batch.run()
    assert sorted(accepted) == [(name, tmp_path) for name in expected]


@pytest.mark.parametrize(
    "url,category",
    [
        ("https://bunkr.cr/a/example", "bunkr"),
        ("https://bunkr.si/f/example.mp4", "bunkr"),
        ("https://cyberdrop.cr/a/abc", "cyberdrop"),
        ("https://www.erome.com/a/hello", "erome"),
        ("https://jpg5.su/a/abc", "jpgfish"),
        ("https://gofile.io/d/demo", "gofile"),
        ("https://imgur.com/a/abcdefg", "imgur"),
        ("https://goonbox.cr/img/example", "goonbox"),
        ("https://www.flickr.com/photos/demo/albums/12345", "flickr"),
    ],
)
def test_gallery_routing(monkeypatch, url, category):
    monkeypatch.setattr(sources, "gallery", lambda source, *args: iter([source.category]))
    assert list(sources.resolve(url, threading.Event(), 0)) == [category]
