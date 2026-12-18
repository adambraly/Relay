"""Handle a single video or manifest, including split audio/video tracks."""

import shutil
import sys
from pathlib import Path

from .media import VIDEOS, ext
from .sources import checkpoint


class Quiet:
    def debug(self, msg):
        pass

    warning = error = debug


def ffmpeg():
    if getattr(sys, "frozen", False):
        return str(Path(sys._MEIPASS) / "ffmpeg.exe")
    from imageio_ffmpeg import get_ffmpeg_exe

    return get_ffmpeg_exe()


def download(item, folder, key, stop, retries, update):
    from yt_dlp import YoutubeDL

    staging = folder / (".relay-" + key)
    if staging.is_symlink() or staging.is_junction():
        raise ValueError("Invalid partial download folder.")
    staging.mkdir(exist_ok=True)
    last = {}

    def progress(event):
        checkpoint(stop)
        received = event.get("downloaded_bytes") or 0
        total = event.get("total_bytes") or event.get("total_bytes_estimate") or 0
        file = event.get("filename")
        delta = max(0, received - last.get(file, 0))
        last[file] = received
        title = event.get("info_dict", {}).get("title") or item.name
        update(name=title, status="Downloading", current=received, total=total, delta=delta)

    def process(event):
        checkpoint(stop)
        update(status="Processing")

    def allowed(info, *, incomplete):
        checkpoint(stop)
        if info.get("is_live"):
            raise ValueError("Live streams are not supported.")
        if not incomplete and info.get("vcodec") == "none":
            raise ValueError("No video track was found.")

    runtimes = {name: {"path": path} for name in ("deno", "node") if (path := shutil.which(name))}
    options = {
        "quiet": True,
        "no_warnings": True,
        "logger": Quiet(),
        "outtmpl": {"default": "media.%(ext)s"},
        "paths": {"home": str(staging)},
        "windowsfilenames": True,
        "overwrites": False,
        "continuedl": True,
        "format": "bv*+ba/b",
        "noplaylist": True,
        "playlistend": 1,
        "match_filter": allowed,
        "ffmpeg_location": ffmpeg(),
        "js_runtimes": runtimes,
        "http_headers": item.headers,
        "progress_hooks": [progress],
        "postprocessor_hooks": [process],
        "retries": retries,
        "fragment_retries": retries,
        "extractor_retries": retries,
        "socket_timeout": 15,
        "skip_unavailable_fragments": False,
        "cachedir": False,
        "concurrent_fragment_downloads": 2,
    }
    update(status="Resolving")
    with YoutubeDL(options) as ydl:
        for cookie in item.cookies or ():
            ydl.cookiejar.set_cookie(cookie)
        info = ydl.extract_info(item.url, download=True)
    checkpoint(stop)
    if info and "entries" in info:
        info = next((entry for entry in info["entries"] if entry), None)
    files = [
        p
        for p in staging.glob("media.*")
        if p.name.count(".") == 1 and ext(p.name) in VIDEOS and p.is_file() and not p.is_symlink()
    ]
    if not info or len(files) != 1:
        raise ValueError("No complete video found. Try an individual video link.")
    file = files[0]
    return file, str(info.get("title") or item.name) + file.suffix
