"""Build the source ZIP from tracked and non-ignored project files, never history or .env."""

import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import KEY, ROOT
from app.snapshot_checks import SECRET
from scripts.verify_snapshots import verify_folder


def archive():
    if not verify_folder(ROOT / "data/snapshots"):
        sys.exit("Cannot archive an incomplete showcase.")
    output = ROOT.parent / "RepoXray-source.zip"
    names = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT
    )
    paths = [ROOT / name for name in names.decode().rstrip("\0").split("\0")]
    files = {}
    for p in paths:
        if not p.is_file():
            continue
        if (
            p.is_symlink()
            or not p.resolve().is_relative_to(ROOT)
            or (p.name.startswith(".env") and p.name != ".env.example")
            or p.suffix in (".zip", ".private", ".log", ".pem", ".key", ".db")
            or ".sqlite" in p.name
        ):
            sys.exit("Unexpected local data in source list.")
        content = p.read_bytes()
        if (KEY and KEY.encode() in content) or (
            p.suffix != ".png" and SECRET.search(content.decode(errors="replace"))
        ):
            sys.exit("Possible secret in project. Refusing to create source archive.")
        files[p.relative_to(ROOT.parent).as_posix()] = content
    temp = output.with_suffix(".partial")
    with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    with zipfile.ZipFile(temp) as z:
        if z.testzip() is not None or any(z.read(name) != data for name, data in files.items()):
            sys.exit("Archive integrity check failed")
    temp.replace(output)
    print("PASS", len(files), "files scanned, archived and compared.", output.name)


if __name__ == "__main__":
    archive()
