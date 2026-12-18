"""Remember transfers by opaque ID and destination, never the signed URL."""

import os
import sqlite3
from threading import Lock

from .media import clean, digest, ext, kind, signature


def destination(root, album):
    if not album:
        return root
    folder = root / clean(album, 80)
    if folder.resolve().parent != root or folder.is_symlink() or folder.is_junction():
        raise ValueError("The album folder points outside the destination.")
    folder.mkdir(exist_ok=True)
    return folder


def transfer_key(folder, item):
    return digest(os.path.normcase(str(folder)) + "\n" + item.identity)


def publish(source, target):
    # Both paths are on the same volume. Never replace an existing file.
    if os.name == "nt":
        source.rename(target)
    else:
        os.link(source, target)
        source.unlink()


class Store:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS saved (key TEXT PRIMARY KEY, name TEXT, size INTEGER, mtime INTEGER)"
            )
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS partial (key TEXT PRIMARY KEY, validator TEXT, total INTEGER)"
            )

    def existing(self, key, folder, expected):
        with self.lock:
            row = self.db.execute("SELECT name, size, mtime FROM saved WHERE key=?", (key,)).fetchone()
            if not row:
                return None
            name, size, mtime = row
            path = folder / name
            if path.parent != folder or path.is_symlink():
                return None
            try:
                stat = path.stat()
            except FileNotFoundError:
                return None
            if stat.st_size == size and stat.st_mtime_ns == mtime and (not expected or size == expected):
                return path

    def partial(self, key):
        with self.lock:
            return self.db.execute("SELECT validator, total FROM partial WHERE key=?", (key,)).fetchone()

    def track(self, key, validator, total):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO partial VALUES (?,?,?)", (key, validator, total))

    def finish(self, key, source, folder, name, mode):
        with source.open("rb") as f:
            detected = signature(f.read(512))
        if not detected:
            source.unlink()
            raise ValueError("The server did not return a supported image or video.")
        if mode != "All media" and mode != kind(detected):
            source.unlink()
            return None
        suffix = ext(name)
        if suffix != detected and {suffix, detected} not in (
            {"jpeg", "jpg"},
            {"jfif", "jpg"},
            {"mp4", "m4v"},
            {"tif", "tiff"},
            {"png", "apng"},
            {"3gp", "mp4"},
        ):
            suffix = detected
        # Treat both slash styles as invalid even if the server runs on Unix.
        stem = clean(name.rsplit(".", 1)[0] if ext(name) else name, 108)
        with self.lock, self.db:
            for i in range(10000):
                candidate = folder / (stem + (f" ({i})" if i else "") + "." + suffix)
                try:
                    publish(source, candidate)
                    break
                except FileExistsError:
                    continue
            else:
                raise ValueError("Too many files with this name.")
            stat = candidate.stat()
            self.db.execute("DELETE FROM partial WHERE key=?", (key,))
            self.db.execute(
                "INSERT OR REPLACE INTO saved VALUES (?,?,?,?)",
                (key, candidate.name, stat.st_size, stat.st_mtime_ns),
            )
            return candidate

    def close(self):
        self.db.close()
