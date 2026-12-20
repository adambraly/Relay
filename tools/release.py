"""Build the public Windows download using only Relay code and notices."""

import hashlib
import io
import os
import re
import subprocess
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from relay import __version__

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = ROOT / "tools" / "windows"
APP = (
    "run.py",
    "relay/__init__.py",
    "relay/art.py",
    "relay/check.py",
    "relay/engine.py",
    "relay/media.py",
    "relay/sources.py",
    "relay/storage.py",
    "relay/video.py",
    "relay/widgets.py",
    "relay/window.py",
)
DOCS = (
    "LICENSE",
    "CREDITS.md",
    "notices/goonbox-dl-MIT.txt",
    "notices/GPL-3.0-only.txt",
    "notices/LGPL-3.0-only.txt",
)


def runtime_lock():
    """Keep the network allowlist and runtime pins consistent with the source."""
    data = (WINDOWS / "runtime.lock").read_text(encoding="ascii")
    packages = {}
    for line in data.splitlines():
        name, version, size, checksum, url = line.split("\t")
        uri = urlsplit(url)
        if not re.fullmatch("[0-9a-f]{64}", checksum) or not 0 < int(size) < 200_000_000:
            raise ValueError(f"Bad checksum or size for {name}")
        if name == "Python":
            if url != f"https://www.python.org/ftp/python/{version}/python-{version}-embed-amd64.zip":
                raise ValueError("Expected the official 64-bit interpreter archive")
        elif (
            uri.scheme != "https" or uri.netloc != "files.pythonhosted.org" or not uri.path.endswith(".whl")
        ):
            raise ValueError(f"Expected an official PyPI wheel for {name}")
        if name.lower() in packages:
            raise ValueError(f"Duplicate runtime dependency: {name}")
        packages[name.lower()] = version
    if not packages.get("python", "").startswith("3.14."):
        raise ValueError("The Windows launcher expects Python 3.14")
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        name, version = line.split("==")
        if packages.get(name.split("[")[0].lower()) != version:
            raise ValueError(f"Refresh runtime.lock for {name}")
    return data.encode("ascii")


def application_archive():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as bundle:
        for name in APP:
            source = (ROOT / name).read_bytes()
            compile(source, name, "exec")
            bundle.writestr(zipfile.ZipInfo(name), source, compress_type=zipfile.ZIP_DEFLATED)
    return stream.getvalue()


def package(icon):
    lock = runtime_lock()
    code = application_archive()
    build_id = __version__ + "-" + hashlib.sha256(lock + code).hexdigest()[:16]
    work = ROOT / "build" / "windows-release"
    out = ROOT / "dist" / "releases" / f"v{__version__}"
    work.mkdir(exist_ok=True, parents=True)
    out.mkdir(exist_ok=True, parents=True)
    (work / "app.zip").write_bytes(code)
    (work / "runtime.lock").write_bytes(lock)
    (work / "build.id").write_text(build_id, encoding="ascii")
    (work / "version.cs").write_text(
        f'[assembly: System.Reflection.AssemblyVersion("{__version__}.0")]\n', encoding="ascii"
    )
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            "/target:winexe",
            "/platform:x64",
            "/optimize+",
            "/codepage:65001",
            "/out:Relay.exe",
            f"/win32icon:{icon}",
            "/resource:app.zip",
            "/resource:runtime.lock",
            "/resource:build.id",
            "/reference:System.IO.Compression.dll",
            "/reference:System.IO.Compression.FileSystem.dll",
            "/reference:System.Windows.Forms.dll",
            "/reference:System.Drawing.dll",
            "version.cs",
            str(WINDOWS / "Launcher.cs"),
        ],
        cwd=work,
        check=True,
    )
    result = out / "Relay-Windows-x64.zip"
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(work / "Relay.exe", "Relay/Relay.exe")
        archive.write(WINDOWS / "Start Here.txt", "Relay/Start Here.txt")
        for name in DOCS:
            archive.write(ROOT / name, "Relay/docs/" + name)
    with zipfile.ZipFile(result) as archive:
        if archive.testzip() is not None:
            raise ValueError("Release archive failed its CRC check")
    digest = hashlib.sha256(result.read_bytes()).hexdigest()
    print(f"{result}\nSHA-256 {digest}")
    return result
