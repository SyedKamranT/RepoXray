import io
import zipfile

import pytest

from app.repo_packer import PACK_CAP, InputError, count, from_zip, github, pack


def archive(names):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        for name in names:
            z.writestr(name, b"\x00foo" if name == "bin" else b"one\r\ntwo")
    return raw.getvalue()


def test_pack():
    raw = archive(
        ["node_modules/a.js", "lib/x.ts", "bin", "package-lock.json", "main.py", ".env", "photo.png"]
    )
    p = from_zip(raw, "demo.zip")
    assert p.prefix == from_zip(raw, "demo.zip").prefix
    assert p.manifest["tree"] == ["lib/x.ts", "main.py"]
    assert "=== FILE: main.py (L1-L2) ===\n0001 | one\n0002 | two" in p.prefix
    assert count(p.prefix) == p.manifest["tokens"] <= PACK_CAP == 3500000


def test_priority():
    entries = [(p, 300, lambda: b"hello\n" * 50) for p in ["tests/a.py", "utils.py", "api/main.py"]]
    result = pack(entries, "r", "abc", 500)
    assert list(result.files) == ["api/main.py"]
    assert len(result.manifest["truncated_files"]) == 2


@pytest.mark.parametrize("path", ["../x", "a/../b", "/x", "C:/x", "a\\..\\x"])
def test_zip_slip(path):
    with pytest.raises(InputError):
        from_zip(archive([path]), "bad.zip")


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/a",
        "https://github.com@localhost/a/b",
        "https://github.com/a/b?x",
        "https://127.0.0.1/a/b",
    ],
)
def test_host(url):
    with pytest.raises(InputError):
        github(url)
