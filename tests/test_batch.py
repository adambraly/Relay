"""Verify transfer scheduling, folder scope and link selection without remote downloads."""

import threading
from collections import Counter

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
        ("https://unsplash.com/collections/12345/landscapes", "unsplash"),
        ("https://www.pexels.com/collections/landscapes-a1b2c3/", "pexels"),
        ("https://www.artstation.com/demo/albums/12345", "artstation"),
        ("https://www.pinterest.com/demo/landscapes/", "pinterest"),
    ],
)
def test_gallery_routing(monkeypatch, url, category):
    monkeypatch.setattr(sources, "gallery", lambda source, *args: iter([source.category]))
    assert list(sources.resolve(url, threading.Event(), 0)) == [category]


def collect_rows(batch):
    batch.run()
    rows = {}
    while not batch.events.empty():
        number, row = batch.events.get()
        if number:
            rows[number] = row
    return rows


def test_retry_only_failed_with_original_row_numbers(monkeypatch, tmp_path):
    # A large gallery with repeated filenames. Completed rows must never even
    # reach the local file check, including on the second manual retry.
    album = "https://example.org/album"
    items = [Media(f"https://cdn.test/{i}.png", "same.png", "album") for i in range(142)]
    calls = []
    attempted = []
    failed = set(range(122, 142))
    ids = {item.identity: i for i, item in enumerate(items)}

    def listing(url, *args):
        calls.append(url)
        yield from items

    def transfer(self, item, folder, key, store, update):
        index = ids[item.identity]
        attempted.append(index)
        assert folder == tmp_path / "album"
        if index < 122:
            update(status="Saved" if index < 8 else "Skipped")
        else:
            original(self, item, folder, key, store, update)

    def fetch(self, item, key, part, *args):
        if ids[item.identity] in failed:
            raise OSError("Unavailable")
        part.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 16)
        return item.name

    original = engine.Batch.transfer
    monkeypatch.setattr(engine, "resolve", listing)
    monkeypatch.setattr(engine.Batch, "transfer", transfer)
    monkeypatch.setattr(engine.Batch, "fetch", fetch)
    batch = engine.Batch([album], tmp_path, tmp_path / "state")
    rows = collect_rows(batch)
    assert Counter(r["status"] for r in rows.values()) == {"Saved": 8, "Skipped": 114, "Failed": 20}
    attempted.clear()
    failed = {130, 135}
    again = batch.retry_failed(engine.Settings(workers=2, mode="Videos", album_folders=False))
    changes = collect_rows(again)
    assert sorted(attempted) == list(range(122, 142))
    assert sorted(changes) == list(range(123, 143))
    assert again.options.workers == 2 and again.options.mode == "All media"
    rows.update(changes)
    attempted.clear()
    failed.clear()
    last = again.retry_failed()
    changes = collect_rows(last)
    assert sorted(attempted) == [130, 135]
    assert sorted(changes) == [131, 136]
    rows.update(changes)
    assert Counter(r["status"] for r in rows.values()) == {"Saved": 28, "Skipped": 114}
    assert not last.failed_files and not last.failed_links
    assert calls == [album]


def test_retry_incomplete_page_skips_known_files(monkeypatch, tmp_path):
    one, two = "https://example.org/a", "https://example.org/b"
    calls = []

    def resolve(url, *args):
        calls.append(url)
        yield Media(url + "/first.jpg")
        if url == two:
            if calls.count(two) == 1:
                raise ValueError("Page two unavailable")
            yield Media(url + "/second.jpg")
            yield Media(url + "/third.jpg")

    monkeypatch.setattr(engine, "resolve", resolve)
    monkeypatch.setattr(engine.Batch, "transfer", lambda *args: args[-1](status="Saved"))
    batch = engine.Batch([one, two], tmp_path, tmp_path / "state")
    rows = collect_rows(batch)
    assert rows[3]["status"] == "Failed"
    again = batch.retry_failed()
    updates = collect_rows(again)
    assert calls == [one, two, two]
    assert {i: r["name"] for i, r in updates.items()} == {3: "second.jpg", 4: "third.jpg"}
    assert all("error" not in row for row in updates.values())
    assert not again.failed_links
