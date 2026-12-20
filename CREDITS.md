# Credits and third-party notices

Relay's original code and artwork are © 2026 Adam Braly and released under the [MIT License](LICENSE). The following projects have their own authors and licenses.

## Design and implementation references

| Project | Contribution to Relay's design |
| --- | --- |
| [Prezcot / goonbox-dl](https://github.com/Prezcot/goonbox-dl) | The desktop workflow, paginated album API, file referrer and interrupted download handling informed Relay's Goonbox implementation. Copyright © 2026 Prezcot. [Original MIT notice](notices/goonbox-dl-MIT.txt). |
| [ZeroHackz / BunkrDownloader-Portable](https://github.com/ZeroHackz/BunkrDownloader-Portable/releases/tag/GUIv2026.12.11) | The portable interface, batch workflow and Bunkr link resolution served as references. [GPL v3](https://github.com/ZeroHackz/BunkrDownloader-Portable/blob/GUIv2026.12.11/LICENSE). |
| [Lysagxra / BunkrDownloader](https://github.com/Lysagxra/BunkrDownloader) | The original Bunkr downloader behind ZeroHackz's fork. Relay uses gallery-dl for its own Bunkr integration. [GPL v3](https://github.com/Lysagxra/BunkrDownloader/blob/main/LICENSE). |
| [Cyberdrop-DL contributors](https://github.com/Cyberdrop-DL/cyberdrop-dl) | Reference for working with multiple file hosts in a single application. [GPL v3](https://github.com/Cyberdrop-DL/cyberdrop-dl/blob/main/LICENSE). |

## Software used by Relay

| Project and contributors | Role | Upstream license |
| --- | --- | --- |
| [gallery-dl](https://codeberg.org/mikf/gallery-dl), Mike Fährmann and contributors | Site recognition, gallery extraction and signed Bunkr URLs | [GPL-2.0-only](https://github.com/mikf/gallery-dl/blob/master/LICENSE) |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) contributors, building on [youtube-dl](https://github.com/ytdl-org/youtube-dl) | Video extraction and transfer | [Unlicense](https://github.com/yt-dlp/yt-dlp/blob/master/LICENSE) for the Python package |
| [yt-dlp-ejs](https://github.com/yt-dlp/ejs), Simon Sawicki and contributors | JavaScript support for yt-dlp | [Unlicense](https://github.com/yt-dlp/ejs/blob/main/LICENSE), including [astring](https://github.com/davidbonnet/astring) by David Bonnet (MIT) and [Meriyah](https://github.com/meriyah/meriyah) by KFlash and contributors (ISC) |
| [Qt for Python](https://doc.qt.io/qtforpython-6/), The Qt Company and contributors | Qt widgets, SVG rendering, PySide6 and Shiboken6 | [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html). The bindings offer LGPL v3, GPL v2 or GPL v3 options. Qt modules have their own terms. |
| [Requests](https://github.com/psf/requests), Kenneth Reitz and contributors | HTTP sessions, downloads and resume requests | [Apache-2.0](https://github.com/psf/requests/blob/main/LICENSE) |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg), ImageIO contributors | Locates the platform's FFmpeg executable | [BSD-2-Clause](https://github.com/imageio/imageio-ffmpeg/blob/main/LICENSE) for the wrapper |
| [FFmpeg developers](https://ffmpeg.org/) and [Gyan Doshi](https://www.gyan.dev/ffmpeg/builds/) | Video processing in a separate executable | [Build-specific licensing](https://ffmpeg.org/legal.html). The Windows 9.0.2 essentials build used for testing reports GPL v3 or later. |

Additional runtime dependencies include [urllib3](https://github.com/urllib3/urllib3) (MIT), [certifi](https://github.com/certifi/python-certifi) (MPL-2.0), [charset-normalizer](https://github.com/jawah/charset_normalizer) (MIT), [idna](https://github.com/kjd/idna) (BSD-3-Clause), [Brotli](https://github.com/google/brotli) (MIT), [websockets](https://github.com/python-websockets/websockets) (BSD-3-Clause), [Mutagen](https://github.com/quodlibet/mutagen) (GPL v2 or later) and [PyCryptodome](https://github.com/Legrandin/pycryptodome) (public domain and BSD terms).

Relay runs on [CPython](https://www.python.org/psf/license/). Thanks to [PyInstaller](https://pyinstaller.org/en/stable/license.html) (GPL with an exception for generated bundles), [pytest](https://github.com/pytest-dev/pytest) (MIT) and [Ruff](https://github.com/astral-sh/ruff) (MIT) for packaging, testing and code checks.

## Source and packaged builds

The repository contains the source for Relay and its Windows launcher. Relay's MIT grant covers the original Relay material only.

The GitHub release ZIP includes the launcher, Relay code, a start guide and these notices. First-time setup obtains the [Python 3.14.11 Windows embeddable package](https://www.python.org/downloads/release/python-31411/) and the libraries listed in the runtime lock directly from their publishers. The downloaded files keep their upstream licenses. The launcher uses the Windows .NET Framework.

Local PyInstaller builds include this file, the project license, package notices and FFmpeg's build information. The [GPL v3](notices/GPL-3.0-only.txt) and [LGPL v3](notices/LGPL-3.0-only.txt) texts come from the [SPDX License List](https://github.com/spdx/license-list-data/tree/main/text).

Before redistributing a combined build, review license compatibility, corresponding source and any relinking requirements for the exact components. In particular, gallery-dl uses GPL v2 only and Requests uses Apache 2.0. See the [Apache Software Foundation's compatibility discussion](https://www.apache.org/licenses/GPL-compatibility.html), [Qt's LGPL guidance](https://www.qt.io/development/open-source-lgpl-obligations) and [FFmpeg's distribution notes](https://ffmpeg.org/legal.html). The local packaging script does not assemble a corresponding-source distribution.
