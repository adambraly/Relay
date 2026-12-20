"""Check the public package allowlist without downloading build dependencies."""

from io import BytesIO
from zipfile import ZipFile

from tools.release import APP, DOCS, ROOT, application_archive, runtime_lock


def test_payload_contains_only_the_app():
    expected = {"run.py", *(f"relay/{p.name}" for p in (ROOT / "relay").glob("*.py"))}
    assert set(APP) == expected
    with ZipFile(BytesIO(application_archive())) as archive:
        assert len(archive.infolist()) == len(expected)
        assert set(archive.namelist()) == expected
        for path in expected:
            assert archive.read(path) == (ROOT / path).read_bytes()
    for doc in DOCS:
        assert (ROOT / doc).is_file()


def test_windows_runtime_lock():
    lines = runtime_lock().decode("ascii").splitlines()
    assert lines[0].startswith("Python\t")
    assert all(line.endswith(".whl") for line in lines[1:])
    assert len({line.split("\t")[0].lower() for line in lines}) == len(lines)
    assert all(line.split("\t")[-1].startswith("https://files.pythonhosted.org/") for line in lines[1:])
