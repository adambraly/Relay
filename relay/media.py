"""Source-independent media names and content checks."""

import re
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote, urlsplit

IMAGES = set("jpg jpeg jpe jfif png apng gif webp avif heif heic tif tiff bmp jxl".split())
VIDEOS = set("mp4 m4v mov webm mkv avi mpg mpeg wmv flv 3gp ts m2ts ogv".split())
STREAMS = {"m3u8", "mpd"}
RESERVED = re.compile(r"(?i)^(?:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³]|CONIN\$|CONOUT\$)$")


def web_url(url: str) -> str:
    url = url.strip().strip("<>")
    if "://" not in url:
        url = "https://" + url
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.port == 0
        or any(c.isspace() or c == "\\" or ord(c) < 32 for c in url)
        or ("." not in parsed.hostname and ":" not in parsed.hostname and parsed.hostname != "localhost")
    ):
        raise ValueError("Enter an HTTP or HTTPS link without credentials.")
    return url


def parse_links(text: str) -> list[str]:
    links = list(dict.fromkeys(web_url(s) for s in text.split()))
    if not links:
        raise ValueError("Paste a media or album link first.")
    return links


def clean(value: str, limit: int = 110) -> str:
    value = re.sub(r'[\x00-\x1f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]', "_", value)
    value = value.strip(" .")[:limit].rstrip(" .") or "untitled"
    if RESERVED.fullmatch(value.split(".")[0].strip()):
        value = "_" + value
    return value


def basename(url: str) -> str:
    return unquote(urlsplit(url).path.rsplit("/", 1)[-1])


def ext(name: str) -> str:
    return Path(name).suffix[1:].lower()


def kind(extension: str) -> str:
    if extension in IMAGES:
        return "Images"
    if extension in VIDEOS or extension in STREAMS:
        return "Videos"
    return ""


def digest(key: str) -> str:
    return sha256(key.encode("utf-8")).hexdigest()[:20]


def signature(data: bytes) -> str:
    """Refuse HTML, archives, executables and other non-media responses."""
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand in (b"heic", b"heix", b"mif1", b"msf1"):
            return "heic"
        return "mov" if brand == b"qt  " else "mp4"
    if data[4:8] in (b"moov", b"wide", b"mdat", b"free"):
        return "mov"
    if data[:4] == b"RIFF":
        return {b"WEBP": "webp", b"AVI ": "avi"}.get(data[8:12], "")
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm" if b"webm" in data[:64] else "mkv"
    if len(data) > 376 and data[0] == data[188] == data[376] == 0x47:
        return "ts"
    if len(data) > 388 and data[4] == data[196] == data[388] == 0x47:
        return "m2ts"
    for magic, extension in (
        (b"\xff\xd8\xff", "jpg"),
        (b"\x89PNG\r\n\x1a\n", "png"),
        (b"GIF87a", "gif"),
        (b"GIF89a", "gif"),
        (b"BM", "bmp"),
        (b"II*\0", "tiff"),
        (b"MM\0*", "tiff"),
        (b"\xff\x0a", "jxl"),
        (b"\0\0\0\x0cJXL ", "jxl"),
        (b"\0\0\x01\xba", "mpg"),
        (b"\x30\x26\xb2\x75\x8e\x66\xcf\x11", "wmv"),
        (b"FLV", "flv"),
        (b"OggS", "ogv"),
    ):
        if data.startswith(magic):
            return extension
    return ""


@dataclass
class Media:
    url: str
    name: str = ""
    folder: str = ""
    size: int = 0
    identity: str = ""
    headers: dict = field(default_factory=dict)
    cookies: object = None
    video: bool = False
    # A single-file page can renew a signed link without rereading its album.
    refresh_url: str = ""

    def __post_init__(self):
        self.url = web_url(self.url)
        self.name = self.name or basename(self.url) or urlsplit(self.url).hostname
        self.identity = digest(self.identity or self.url)
        self.folder = clean(self.folder, 80) if self.folder else ""
