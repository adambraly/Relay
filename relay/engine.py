"""One listing producer, a bounded queue, and a reusable HTTP session per worker."""

import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, replace
from email.message import Message
from pathlib import Path
from queue import SimpleQueue
from urllib.parse import urlsplit

import requests

from .media import Media, ext, kind, signature
from .sources import TIMEOUT, TRANSIENT, Stopped, checkpoint, resolve, session
from .storage import Store, destination, transfer_key


@dataclass(frozen=True)
class Settings:
    workers: int = 4
    retries: int = 3
    mode: str = "All media"
    album_folders: bool = True


@dataclass(frozen=True)
class FailedFile:
    item: Media
    host: str
    refresh: bool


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
        # Keep request details in memory only for failures, outside the UI events.
        self.failed_files: dict[int, FailedFile] = {}
        self.failed_links: dict[str, int] = {}
        self._worker_failures = SimpleQueue()

    def retry_failed(self, settings=None):
        """Build a new run from the outstanding rows of a finished batch."""
        options = self.options
        if settings is not None:
            options = replace(options, workers=settings.workers, retries=settings.retries)
        batch = Batch(list(self.failed_links), self.root, self.database, options)
        batch.rows = self.rows
        if self.failed_links:
            batch.seen = self.seen.copy()
        batch.failed_files = self.failed_files.copy()
        batch.failed_links = self.failed_links.copy()
        return batch

    def start(self):
        self.thread = threading.Thread(target=self.run, name="Relay", daemon=True)
        self.thread.start()

    def new_row(self, name, status, total=0, *, row=None, **fields):
        if row is None:
            self.rows += 1
            row = self.rows
        update = Progress(self.events, row)
        update(name=name, status=status, current=0, total=total, **fields)
        return update

    def wait_for_slot(self, pending):
        while len(pending) >= self.options.workers * 2:
            done, _ = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
            pending.difference_update(done)
            checkpoint(self.stop)

    def retry_files(self, pool, pending, store):
        for row, failed in sorted(self.failed_files.items()):
            checkpoint(self.stop)
            self.wait_for_slot(pending)
            item = failed.item
            update = self.new_row(item.name, "Queued", item.size, row=row, host=failed.host)
            try:
                folder = destination(self.root, item.folder if self.options.album_folders else "")
                if failed.refresh:
                    update(status="Resolving")
                    # Only accept the same file. Keep its original folder, name and resume key.
                    for fresh in resolve(item.refresh_url, self.stop, self.options.retries):
                        if fresh.identity == item.identity:
                            item.url = fresh.url
                            item.headers = fresh.headers
                            item.cookies = fresh.cookies
                            break
                    else:
                        raise ValueError("Could not renew this file's download link.")
                key = transfer_key(folder, item)
                pending.add(pool.submit(self.transfer, item, folder, key, store, update))
                del self.failed_files[row]
            except Stopped:
                del self.failed_files[row]
                update(status="Stopped")
                raise
            except Exception as exc:
                update(status="Failed", error=describe(exc))

    def run(self):
        store = None
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            store = Store(self.database)
            with ThreadPoolExecutor(max_workers=self.options.workers, thread_name_prefix="Media") as pool:
                pending = set()
                self.retry_files(pool, pending, store)
                for url in self.urls:
                    checkpoint(self.stop)
                    host = urlsplit(url).hostname
                    self.events.put((0, {"listing": host}))
                    # Reopen a source only when its listing failed. Reuse that error
                    # row for the first new file and ignore previously discovered keys.
                    slot = self.failed_links.pop(url, None)
                    if slot is not None:
                        self.new_row(host, "Resolving", row=slot)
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
                            self.wait_for_slot(pending)
                            update = self.new_row(item.name, "Queued", total=item.size, host=host, row=slot)
                            slot = None
                            pending.add(pool.submit(self.transfer, item, folder, key, store, update))
                        if not found:
                            raise ValueError("No matching media found. Check the link and media filter.")
                        if slot is not None:
                            self.new_row(host, "Skipped", row=slot)
                    except Stopped:
                        if slot is not None:
                            self.new_row(host, "Stopped", row=slot)
                        raise
                    except Exception as exc:
                        error = self.new_row(host, "Failed", row=slot, error=describe(exc))
                        self.failed_links[url] = error.row
                self.events.put((0, {"listing": ""}))
        except Stopped:
            pass
        except Exception as exc:
            if self.failed_files or self.failed_links:
                for row, failed in self.failed_files.items():
                    self.new_row(failed.item.name, "Failed", row=row, error=describe(exc))
                for url, row in self.failed_links.items():
                    self.new_row(urlsplit(url).hostname, "Failed", row=row, error=describe(exc))
            else:
                self.new_row("Destination or transfer error", "Failed", error=describe(exc))
        finally:
            # The executor has joined. No worker can add more failures now.
            while not self._worker_failures.empty():
                row, failed = self._worker_failures.get()
                self.failed_files[row] = failed
            for client in self.sessions:
                client.close()
            self.sessions.clear()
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
                refresh = bool(
                    item.refresh_url
                    and isinstance(exc, requests.HTTPError)
                    and exc.response is not None
                    and exc.response.status_code in (401, 403, 404, 410)
                )
                self._worker_failures.put((update.row, FailedFile(item, update.latest["host"], refresh)))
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
