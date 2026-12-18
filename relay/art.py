"""Small vector assets rendered at the screen's scale."""

from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

INK = "#e9e9ef"
DIM = "#a5a8b6"
ACCENT = "#afa0ff"
GREEN = "#6bdfb5"
RED = "#ff9498"

PATHS = {
    "link": "M10 14l4-4M7.5 11.5l-2.2 2.2a4 4 0 0 0 5.7 5.7l2.3-2.3M16.5 12.5l2.2-2.2a4 4 0 0 0-5.7-5.7l-2.3 2.3",
    "paste": "M9 5H6q-2 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7q0-2-2-2h-3M9 3h6v5H9zM9 12h6m-6 4h4",
    "download": "M12 3v12m-5-5 5 5 5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4",
    "folder": "M2.5 6a2 2 0 0 1 2-2h5l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2zM3 10h18",
    "open": "M3 18V6q0-2 2-2h4l2 2h7q2 0 2 2M3 18l2.5-7h17l-3 9H5q-2 0-2-2z",
    "settings": "M3 7h4m6 0h8M7 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0M3 17h8m6 0h4m-10 0a3 3 0 1 0 6 0 3 3 0 1 0-6 0",
    "globe": "M2.5 12a9.5 9.5 0 1 0 19 0 9.5 9.5 0 1 0-19 0M2.5 12h19M12 2.5c-5 3-5 16 0 19 5-3 5-16 0-19z",
    "stop": "M6 6h12v12H6z",
    "retry": "M4 5v6h6M4.3 10a8 8 0 1 1 1 7",
    "speed": "M4 18a9.5 9.5 0 1 1 16 0M12 15l5-6m-6 6a1 1 0 1 0 2 0 1 1 0 1 0-2 0",
    "photo": "M5 3.5h14q2 0 2 2v13q0 2-2 2H5q-2 0-2-2v-13q0-2 2-2zM3 17l5-5 3 3 4-5 6 7M8 8.5a1 1 0 1 0 2 0 1 1 0 1 0-2 0",
    "video": "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2zM10 9l5 3-5 3z",
    "tick": "M4 12l5 5L20 6",
    "clear": "M4 7h16M9 4h6m-9 3 1 13h10l1-13m-8 4v5m4-5v5",
    "external": "M8 6H4v14h14v-4m-7-3 9-9h-6m6 0v6",
    "alert": "M12 7v6m0 3v.3M2.5 12a9.5 9.5 0 1 0 19 0 9.5 9.5 0 1 0-19 0",
}

LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
<defs><linearGradient id="a" x2=".9" y2="1"><stop stop-color="#c2afff"/><stop offset="1" stop-color="#8268ff"/></linearGradient></defs>
<rect width="48" height="48" rx="14" fill="url(#a)"/>
<path d="M13 18l11 11 11-11M24 10v18M13 36h22" fill="none" stroke="#1a1533" stroke-linecap="round" stroke-linejoin="round" stroke-width="4.5"/></svg>"""
EMPTY = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 150 92">
<defs><linearGradient id="a" x2=".2" y2="1"><stop stop-color="#3a384e"/><stop offset="1" stop-color="#232333"/></linearGradient></defs>
<g stroke="#595470" stroke-width="1.6" fill="none" stroke-linecap="round">
<path d="M15 48h6m-3-3v6M120 12h8m-4-4v8M131 60h3M33 15h2"/>
<circle cx="20" cy="70" r="1.5"/><circle cx="102" cy="5" r="1"/>
<g transform="rotate(-13 55 43)"><rect x="32" y="19" width="54" height="44" rx="7" fill="#252535" stroke="#676180"/>
<circle cx="46" cy="32" r="4" fill="#807498" stroke="none"/>
<path d="M33 54l13-12 9 7 14-15 16 16" stroke="#80779e" stroke-width="2.5"/></g>
<g transform="rotate(10 88 47)"><rect x="58" y="24" width="59" height="47" rx="8" fill="url(#a)" stroke="#9284c3"/>
<path d="M82 39q0-3 3-1l13 8q2 1.5 0 3l-13 8q-3 2-3-1z" fill="#b3a4e7" stroke="none"/></g>
<circle cx="105" cy="66" r="16" fill="#ac98ff" stroke="#18191e" stroke-width="3"/>
<path d="M105 59v13m-5-5 5 5 5-5" stroke="#201d31" stroke-width="2.5"/>
</g></svg>"""


def render(svg, width, height, scale=2):
    pixmap = QPixmap(width * scale, height * scale)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


@lru_cache(maxsize=80)
def icon(name, color=DIM, size=18):
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{PATHS[name]}" '
        f'fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    return QIcon(render(svg, size, size))


def app_icon():
    image = QIcon()
    for n in (16, 24, 32, 48, 64, 128, 256):
        image.addPixmap(render(LOGO, n, n, 1), QIcon.Normal)
    return image
