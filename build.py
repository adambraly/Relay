"""Build Relay with the current virtual environment, then test the frozen executable."""

import os
import shutil
import struct
import subprocess
import sys
from argparse import ArgumentParser
from importlib import metadata
from pathlib import Path

from imageio_ffmpeg import get_ffmpeg_exe

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
DIST = ROOT / "dist" / "Relay"


def make_icon():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QGuiApplication

    from relay.art import LOGO, render

    app = QGuiApplication([])
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    data = bytearray()
    headers = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    for size in sizes:
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        assert render(LOGO, size, size, 1).save(buffer, "PNG")
        offset = 6 + 16 * len(sizes) + len(data)
        headers.extend(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, buffer.size(), offset))
        data.extend(bytes(buffer.data()))
    (BUILD / "relay.ico").write_bytes(headers + data)
    app.quit()


def notices():
    for name in ("README.md", "LICENSE", "CREDITS.md"):
        shutil.copy2(ROOT / name, DIST / name)
    (DIST / "docs").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "docs" / "relay.png", DIST / "docs" / "relay.png")
    shutil.copytree(ROOT / "notices", DIST / "Notices", dirs_exist_ok=True)
    versions = []
    for name in (
        "gallery-dl",
        "yt-dlp",
        "yt-dlp-ejs",
        "PySide6-Essentials",
        "shiboken6",
        "requests",
        "imageio-ffmpeg",
        "urllib3",
        "certifi",
        "idna",
        "charset-normalizer",
        "mutagen",
        "pycryptodomex",
        "websockets",
        "brotli",
    ):
        package = metadata.distribution(name)
        versions.append(f"{name}=={package.version}")
        directory = DIST / "Notices" / name
        directory.mkdir(parents=True, exist_ok=True)
        for file in package.files or ():
            if ".dist-info/" in str(file) and ("licen" in str(file).lower() or file.name == "COPYING"):
                shutil.copy2(package.locate_file(file), directory / file.name)
    (DIST / "Notices" / "versions.txt").write_text("\n".join(versions) + "\n", encoding="utf-8")
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", DIST / "Notices" / "Python.txt")
    with (DIST / "Notices" / "FFmpeg.txt").open("wb") as notice:
        subprocess.run(
            [str(BUILD / "ffmpeg.exe"), "-L"], stdout=notice, stderr=subprocess.STDOUT, check=True
        )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--release", action="store_true", help="Build the public Windows launcher ZIP")
    args = parser.parse_args()
    os.chdir(ROOT)
    BUILD.mkdir(exist_ok=True)
    make_icon()
    if args.release:
        from tools.release import package

        package(BUILD / "relay.ico")
        return
    shutil.copy2(get_ffmpeg_exe(), BUILD / "ffmpeg.exe")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--windowed",
            "--onedir",
            "--name",
            "Relay",
            "--icon",
            str(BUILD / "relay.ico"),
            "--specpath",
            "build",
            "--collect-submodules",
            "gallery_dl",
            "--collect-submodules",
            "yt_dlp.extractor",
            "--collect-all",
            "yt_dlp_ejs",
            "--exclude-module",
            "imageio_ffmpeg",
            "--add-binary",
            f"{BUILD / 'ffmpeg.exe'};.",
            "--noupx",
            "run.py",
        ],
        check=True,
    )
    notices()
    subprocess.run([str(DIST / "Relay.exe"), "--self-test"], check=True, timeout=90)
    print("Bundle passed self-test.")
    shutil.make_archive(str(DIST.parent / "Relay-Windows-x64"), "zip", DIST.parent, "Relay")


if __name__ == "__main__":
    main()
