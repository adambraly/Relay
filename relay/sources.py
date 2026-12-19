"""Turn a pasted link into a lazy stream. Only the producer visits listing pages."""

import logging
import re
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

import requests

from .media import STREAMS, Media, basename, clean, digest, ext, kind, web_url

TIMEOUT = (8, 18)
TRANSIENT = {408, 425, 429, 500, 502, 503, 504}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"


class Stopped(Exception):
    pass


def checkpoint(stop, delay=0):
    if stop.wait(delay):
        raise Stopped()


def session():
    client = requests.Session()
    client.headers.update({"User-Agent": UA})
    return client


def listing(client, url, stop, retries):
    for attempt in range(retries + 1):
        checkpoint(stop)
        try:
            response = client.get(url, stream=True, timeout=TIMEOUT)
            if response.status_code not in TRANSIENT or attempt == retries:
                response.raise_for_status()
                return response
            delay = response.headers.get("Retry-After", "")
            response.close()
        except (requests.ConnectionError, requests.Timeout):
            if attempt == retries:
                raise
            delay = ""
        checkpoint(stop, min(60, int(delay)) if delay.isdigit() else 2**attempt)


def album_folder(title, album_id):
    return f"{clean(str(title or 'Album'), 52)} ({clean(str(album_id), 22)})"


def goonbox(code, stop, retries):
    """Support both the full album page API and the follow-up /images listing."""
    root = "https://goonbox.cr/"
    endpoint = root + "api/albums/" + code
    with session() as client:
        client.headers.update({"Accept": "application/json", "Referer": root})
        page = last = 1
        ids = set()
        listing_url = endpoint
        while page <= last:
            checkpoint(stop, 0.3 if page > 1 else 0)
            with listing(client, f"{listing_url}?page={page}", stop, retries) as reply:
                data = reply.json()
            if page == 1 and data.get("redirect"):
                redirect = urljoin(root, data["redirect"])
                if not redirect.startswith(root + "api/albums/"):
                    raise ValueError("Unexpected album redirect.")
                endpoint = listing_url = redirect.split("?")[0]
                with listing(client, endpoint, stop, retries) as reply:
                    data = reply.json()
            pages = data.get("pagination") or {}
            rows = data.get("images") or []
            if page == 1:
                folder = album_folder((data.get("album") or {}).get("title"), code)
                last = int(pages.get("last_page", 1))
                if last > 1000:
                    raise ValueError("Album exceeds 1,000 pages.")
            elif int(pages.get("current_page", page)) != page or not any(
                r.get("encoded_id", r.get("original_url")) not in ids for r in rows
            ):
                if listing_url != endpoint:
                    raise ValueError(f"Could not load album page {page}.")
                listing_url = endpoint + "/images"
                continue
            for row in rows:
                link = row.get("original_url")
                key = row.get("encoded_id") or link
                if not link or key in ids:
                    continue
                ids.add(key)
                yield Media(
                    urljoin(root, link),
                    row.get("original_filename"),
                    folder,
                    int(row.get("size_bytes") or 0),
                    f"goonbox:{key}",
                    {"Referer": root},
                    refresh_url=root + "img/" + quote(str(key), safe="") if row.get("encoded_id") else "",
                )
            page += 1


class ExtractorLog(logging.Logger):
    def __init__(self):
        super().__init__("relay.gallery", logging.ERROR)
        self.addHandler(logging.NullHandler())
        self.errors = []

    def traceback(self, error):
        pass

    def error(self, msg, *args, **kwargs):
        self.errors.append(str(msg) % args if args else str(msg))


def gallery(source, stop, visited, depth=0):
    from gallery_dl import extractor
    from gallery_dl.extractor.message import Message

    if depth > 6 or source.url in visited:
        return
    visited.add(source.url)
    source.log = log = ExtractorLog()
    source.sleep = lambda seconds, *args: checkpoint(stop, seconds)
    folder = ""
    try:
        for message, link, data in source:
            checkpoint(stop)
            if message == Message.Queue:
                cls = data.get("_extractor")
                child = cls.from_url(link) if cls else extractor.find(link)
                if child:
                    yield from gallery(child, stop, visited, depth + 1)
                elif link.startswith(("http://", "https://")):
                    yield Media(link, video=not bool(kind(ext(basename(link)))))
                continue
            if message == Message.Directory:
                folder = ""
                if data.get("album_id") and source.subcategory == "album":
                    folder = album_folder(data.get("album_name") or data.get("title"), data["album_id"])
                elif source.subcategory not in ("media", "image", "file", "direct-link"):
                    title = data.get("album_name") or data.get("title") or source.category.capitalize()
                    folder = album_folder(title, digest(source.url)[:8])
                continue
            if message != Message.Url:
                continue
            stream = link.startswith(("ytdl:", "yt-dlp:"))
            if stream:
                link = link.partition(":")[2]
            if not link.startswith(("http://", "https://")):
                continue
            name = str(data.get("filename") or "")
            suffix = str(data.get("extension") or "").lstrip(".").lower()
            if name and suffix and ext(name) != suffix:
                name += "." + suffix
            headers = {
                k: v
                for k, v in source.session.headers.items()
                if k.lower() in ("referer", "user-agent", "origin")
            }
            headers.update(
                {
                    k: v
                    for k, v in (data.get("_http_headers") or {}).items()
                    if k.lower() in ("referer", "user-agent", "origin", "accept")
                }
            )
            identity = ""
            refresh_url = ""
            if source.category == "bunkr" and data.get("id_url"):
                identity = "bunkr:" + str(data["id_url"])
                if data.get("slug"):
                    refresh_url = source.root + "/f/" + quote(data["slug"], safe="")
            if source.category == "goonbox" and data.get("encoded_id"):
                identity = "goonbox:" + str(data["encoded_id"])
                refresh_url = source.root + "/img/" + quote(str(data["encoded_id"]), safe="")
            size = data.get("size_bytes") or data.get("size") or 0
            yield Media(
                link,
                name,
                folder,
                size if isinstance(size, int) else 0,
                identity,
                headers,
                source.session.cookies.copy(),
                stream or ext(basename(link)) in STREAMS,
                refresh_url=refresh_url,
            )
        if log.errors:
            raise ValueError(f"{len(log.errors)} extraction error(s). {log.errors[0]}")
    finally:
        if source.session is not None:
            source.session.close()


class Page(HTMLParser):
    """Prefer full media links over thumbnails. Never execute page scripts."""

    def __init__(self, url):
        super().__init__()
        self.base = url
        self.links = {}
        self.images = {}
        self.preview = {}
        self.in_audio = False
        self.in_media_anchor = False
        self.in_title = False
        self.title = ""

    def handle_data(self, data):
        if self.in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "a":
            self.in_media_anchor = False
        if tag == "audio":
            self.in_audio = False
        if tag == "title":
            self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        src = attrs.get("src")
        if tag == "title":
            self.in_title = True
        elif tag == "audio":
            self.in_audio = True
        elif tag == "base" and attrs.get("href"):
            self.base = urljoin(self.base, attrs["href"])
        elif tag == "a":
            self.in_media_anchor = self.add(self.links, attrs.get("href"), True)
        elif tag in ("video", "source") and not self.in_audio:
            self.add(self.links, src)
        elif tag == "img" and not self.in_media_anchor:
            full = attrs.get("data-original") or attrs.get("data-src")
            candidates = [s.split() for s in (attrs.get("srcset") or "").split(",") if s.strip()]
            if candidates:
                full = max(candidates, key=lambda c: int(c[-1][:-1]) if c[-1][:-1].isdigit() else 0)[0]
            self.add(self.images, full or src)
        elif tag == "meta" and attrs.get("property") in ("og:video", "og:video:url", "og:image"):
            self.add(self.preview, attrs.get("content"))

    def add(self, target, raw, require_extension=False):
        if not raw:
            return
        try:
            url = web_url(urljoin(self.base, raw))
        except ValueError:
            return
        if not require_extension or kind(ext(basename(url))):
            target[url] = None
            return True


def generic(url, stop, retries):
    with session() as client, listing(client, url, stop, retries) as response:
        mime = response.headers.get("Content-Type", "").partition(";")[0].lower()
        if mime not in ("text/html", "application/xhtml+xml"):
            stream = "mpegurl" in mime or "dash+xml" in mime
            yield Media(url, video=stream)
            return
        parser = Page(response.url)
        buf = bytearray()
        for chunk in response.iter_content(65536):
            checkpoint(stop)
            buf.extend(chunk)
            if len(buf) > 8 * 1024 * 1024:
                raise ValueError("Page exceeds 8 MB. Try a direct file link.")
        parser.feed(buf.decode(response.encoding or "utf-8", "replace"))
        parser.close()
        links = (parser.links | parser.images) or parser.preview
        if not links:
            # yt-dlp's generic resolver can also recognize embedded players.
            yield Media(url, video=True)
        else:
            folder = (
                album_folder(parser.title or urlsplit(url).hostname, digest(url)[:8])
                if len(links) > 1
                else ""
            )
            for link in links:
                yield Media(
                    link,
                    folder=folder,
                    headers={"Referer": response.url},
                    cookies=client.cookies.copy(),
                    video=ext(basename(link)) in STREAMS,
                )


def resolve(url, stop, retries):
    parsed = urlsplit(url)
    if parsed.hostname in ("goonbox.cr", "www.goonbox.cr"):
        match = re.fullmatch(r"/a/(?:[^/]+\.)?([\w-]+)/?", parsed.path)
        if match:
            yield from goonbox(match[1], stop, retries)
            return
    extension = ext(basename(url))
    if extension in STREAMS:
        yield Media(url, video=True)
        return
    # File landing pages can themselves end in a media suffix.
    if kind(extension) and not re.search(r"(^|\.)(?:bunkr+|goonbox|cyberdrop)\.", parsed.hostname):
        yield Media(url)
        return
    from gallery_dl import config, extractor

    config.set(("cache",), "file", ":memory:")
    config.set(("extractor",), "timeout", 15)
    config.set(("extractor",), "retries", retries)
    source = extractor.find(url)
    if source and source.category != "directlink":
        yield from gallery(source, stop, set())
        return
    if kind(extension):
        yield Media(url)
        return
    from yt_dlp.extractor import gen_extractor_classes

    if any(ie.ie_key() != "Generic" and ie.suitable(url) for ie in gen_extractor_classes()):
        yield Media(url, video=True)
        return
    yield from generic(url, stop, retries)
