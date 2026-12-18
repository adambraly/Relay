"""One listing producer, a bounded queue, and a reusable HTTP session per worker."""

import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from queue import SimpleQueue
from urllib.parse import urlsplit

import requests

from .media import ext, kind, signature
from .sources import TIMEOUT, TRANSIENT, Stopped, checkpoint, resolve, session
from .storage import Store, destination, transfer_key


@dataclass(frozen=True)
class Settings:
    workers: int = 4
    retries: int = 3
    mode: str = "All media"
    album_folders: bool = True


def describe(error):
    if isinstance(error, requests.HTTPError):
        code = error.response.status_code
        note = {
            403: "Access denied. The link may have expired.",
            404: "File or page not found.",
            429: "The server is rate-limiting requests. Try later.",
        }.get(code, error.response.reason)
        return f"HTTP {code} · {note}"
    if isinstance(error, requests.Timeout):
        return "The server took too long to respond."
    if isinstance(error, requests.ConnectionError):
        return "Could not connect. Check the link and your connection."
    message = getattr(error, "message", None) or str(error) or type(error).__name__
    return re.sub(r"https?://[^\s]+", "[link]", str(message)).strip()[:400]


class Progress:
    """Consolidate frequent byte updates before handing them to the UI."""

    def __init__(self, events, row):
        self.events = events
        self.row = row
        self.latest = {}
        self.delta = 0
        self.next = 0

    def __call__(self, delta=0, **fields):
        self.latest.update(fields)
        self.delta += delta
        now = time.monotonic()
        if delta and now < self.next:
            return
        self.events.put((self.row, {**self.latest, "delta": self.delta}))
        self.delta = 0
        self.next = now + 0.12


class Retry(Exception):
    pass


def receive(client, item, store, key, part, stop, update):
    if part.is_symlink():
        raise ValueError("Invalid partial download path.")
    record = store.partial(key)
    offset = part.stat().st_size if record and part.is_file() else 0
    if offset and (
        offset >= (record[1] or float("inf")) or (item.size and record[1] and record[1] != item.size)
    ):
        offset = 0
    headers = {**item.headers, "Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
        if record[0]:
            headers["If-Range"] = record[0]
    client.cookies.clear()
    with client.get(
        item.url, headers=headers, cookies=item.cookies, stream=True, timeout=TIMEOUT
    ) as response:
        if offset and response.status_code == 416:
            part.unlink()
            return None
        response.raise_for_status()
        if urlsplit(response.url).path.endswith(("/maint.mp4", "/maintenance-vid.mp4")):
            raise Retry("The file server is undergoing maintenance.")
        if response.history and urlsplit(response.url).path == "/removed.png":
            raise ValueError("The original image was removed.")
        h = response.headers
        if "html" in h.get("Content-Type", "").lower():
            raise ValueError("The host returned a web page. Try the original public link.")
        validator = h.get("ETag", "")
        if not validator or validator.startswith("W/"):
            validator = h.get("Last-Modified", "")
        total = int(h.get("Content-Length") or 0)
        if h.get("Content-Encoding", "identity").lower() != "identity":
            total = 0
        if response.status_code == 206:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", h.get("Content-Range", ""))
            if not match or int(match[1]) != offset or int(match[2]) + 1 != int(match[3]):
                raise ValueError("Invalid byte range from server. Partial file kept.")
            total = int(match[3])
            if offset and (
                (record[1] and record[1] != total) or (validator and record[0] and validator != record[0])
            ):
                part.unlink()
                return None
        else:
            # Unconditional 200 after a Range means we must truncate, never append.
            offset = 0
        name = item.name
        if "Content-Disposition" in h and not kind(ext(name)):
            msg = Message()
            msg["Content-Disposition"] = h["Content-Disposition"]
            name = msg.get_filename() or name
        if item.size and total and item.size != total:
            raise Retry("File size differs from the album listing.")
        total = total or item.size
        update(name=name, current=offset, total=total, status="Downloading")
        with part.open("ab" if offset else "wb") as out:
            store.track(key, validator, total)
            for chunk in response.iter_content(128 * 1024):
                checkpoint(stop)
                out.write(chunk)
                offset += len(chunk)
                if offset == len(chunk) and offset >= 512 and not signature(chunk):
                    out.close()
                    part.unlink()
                    raise ValueError("The file is not a supported image or video.")
                update(current=offset, delta=len(chunk))
        if not offset or (total and offset != total):
            raise Retry("Transfer ended before all bytes arrived.")
        return name


class Batch:
    def __init__(self, urls, folder, database, settings=Settings()):
        self.urls = urls
        self.root = Path(folder).expanduser().resolve()
        self.database = Path(database)
        self.options = settings
        self.events = SimpleQueue()
        self.stop = threading.Event()
        self.local = threading.local()
        self.sessions = []
        self.seen = set()
        self.rows = 0

    def start(self):
        self.thread = threading.Thread(target=self.run, name="Relay", daemon=True)
        self.thread.start()

    def new_row(self, name, status, total=0, **fields):
        self.rows += 1
        update = Progress(self.events, self.rows)
        update(name=name, status=status, current=0, total=total, **fields)
        return update

    def run(self):
        store = None
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            store = Store(self.database)
            with ThreadPoolExecutor(max_workers=self.options.workers, thread_name_prefix="Media") as pool:
                pending = set()
                for url in self.urls:
                    checkpoint(self.stop)
                    host = urlsplit(url).hostname
                    self.events.put((0, {"listing": host}))
                    found = False
                    try:
                        for item in resolve(url, self.stop, self.options.retries):
                            checkpoint(self.stop)
                            media_type = "Videos" if item.video else kind(ext(item.name))
                            if media_type and self.options.mode not in ("All media", media_type):
                                continue
                            if not media_type and ext(item.name) in {
                                "zip",
                                "rar",
                                "7z",
                                "exe",
                                "mp3",
                                "wav",
                                "pdf",
                                "txt",
                            }:
                                continue
                            found = True
                            folder = destination(
                                self.root, item.folder if self.options.album_folders else ""
                            )
                            key = transfer_key(folder, item)
                            if key in self.seen:
                                continue
                            self.seen.add(key)
                            while len(pending) >= self.options.workers * 2:
                                _, pending = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
                                checkpoint(self.stop)
                            update = self.new_row(item.name, "Queued", total=item.size, host=host)
                            pending.add(pool.submit(self.transfer, item, folder, key, store, update))
                        if not found:
                            raise ValueError("No matching media found. Check the link and media filter.")
                    except Stopped:
                        raise
                    except Exception as exc:
                        self.new_row(host, "Failed", error=describe(exc))
                self.events.put((0, {"listing": ""}))
        except Stopped:
            pass
        except Exception as exc:
            self.new_row("Destination or transfer error", "Failed", error=describe(exc))
        finally:
            for client in self.sessions:
                client.close()
            if store:
                store.close()
            self.events.put((0, {"done": True, "stopped": self.stop.is_set()}))

    def transfer(self, item, folder, key, store, update):
        try:
            checkpoint(self.stop)
            existing = store.existing(key, folder, item.size)
            if existing:
                size = existing.stat().st_size
                update(name=existing.name, current=size, total=size, status="Skipped", path=str(existing))
                return
            if item.video:
                from . import video

                part, name = video.download(item, folder, key, self.stop, self.options.retries, update)
            else:
                part = folder / (".relay-" + key + ".part")
                name = self.fetch(item, key, part, store, update)
            checkpoint(self.stop)
            saved = store.finish(key, part, folder, name, self.options.mode)
            if item.video:
                try:
                    part.parent.rmdir()
                except OSError:
                    pass
            if saved:
                size = saved.stat().st_size
                update(name=saved.name, current=size, total=size, status="Saved", path=str(saved))
            else:
                update(status="Filtered")
        except Stopped:
            update(status="Stopped")
        except Exception as exc:
            if self.stop.is_set():
                update(status="Stopped")
            else:
                update(status="Failed", error=describe(exc))

    def fetch(self, item, key, part, store, update):
        if not hasattr(self.local, "client"):
            self.local.client = session()
            self.sessions.append(self.local.client)
        for attempt in range(self.options.retries + 1):
            checkpoint(self.stop)
            update(status="Connecting")
            try:
                for _ in range(2):
                    name = receive(self.local.client, item, store, key, part, self.stop, update)
                    if name:
                        return name
                raise Retry("Could not restart the partial file.")
            except (requests.RequestException, Retry) as exc:
                if attempt == self.options.retries:
                    raise
                retry_after = ""
                if isinstance(exc, requests.HTTPError):
                    if exc.response.status_code not in TRANSIENT:
                        raise
                    retry_after = exc.response.headers.get("Retry-After", "")
                delay = min(int(retry_after), 90) if retry_after.isdigit() else 2**attempt
                update(status=f"Retry in {delay}s")
                checkpoint(self.stop, delay)
