import hashlib
import io
import ipaddress
import math
import os
import re
import signal
import socket
import stat
import subprocess
import tempfile
import time
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath

import tiktoken

from .config import MB, PACK_CAP, ZIP_LIMIT

SKIP = set(
    ".git node_modules .next dist build out target vendor __pycache__ .venv venv __snapshots__ .cache coverage .idea .tox".split()
)
LOCKS = set(
    "package-lock.json pnpm-lock.yaml yarn.lock poetry.lock cargo.lock uv.lock bun.lock .npmrc .pypirc".split()
)
BINARY = set(
    "jpg jpeg png gif bmp svg webp ico tiff avif mp3 wav mp4 mov avi webm woff woff2 ttf eot otf pdf zip gz tar 7z exe dll dylib so jar class o pyc wasm db sqlite bin pem key p12".split()
)


class InputError(ValueError):
    pass


@lru_cache
def encoder():
    return tiktoken.get_encoding("cl100k_base")


def count(text):
    # Limit the cost of pathological, unbroken input (including generated assets).
    tokens = 0
    for part in re.split(r"(\S{8192,})", text):
        if len(part) >= 8192 and not re.search(r"\s", part):
            tokens += sum(
                len(encoder().encode_ordinary(part[i : i + 4096])) for i in range(0, len(part), 4096)
            )
        else:
            tokens += len(encoder().encode_ordinary(part))
    return math.ceil(tokens * 1.08)


@dataclass
class Packed:
    prefix: str
    files: dict[str, list[str]]
    manifest: dict


def priority(path):
    p = path.lower()
    if re.search(r"(^|[/_.-])(tests?|spec|docs?|readme|examples?)([/_.-]|$)", p) or p.endswith(".md"):
        return 3
    if re.search(
        r"(^|[/_.-])(main|app|index|server|auth\w*|security|middleware|api|routes?|controllers?|schema\w*|migrations?|config\w*|docker\w*|ci|github|terraform|infra|settings|manage|entrypoint)([/_.-]|$)",
        p,
    ) or p.endswith((".tf", ".sql")):
        return 0
    if re.search(r"util|types|client|sdk|shared|helpers?", p):
        return 2
    return 1


def valid_path(path):
    if (
        len(path) > 1024
        or re.search(r"[:\\\x00-\x1f\x7f]", path)
        or any(x in ("", ".", "..") for x in path.split("/"))
    ):
        raise InputError("Unsafe archive or repository path.")


def excluded(path, size):
    p = PurePosixPath(path.lower())
    return (
        bool(SKIP.intersection(p.parts))
        or p.name in LOCKS
        or (p.name.startswith(".env") and p.name != ".env.example")
        or p.suffix[1:] in BINARY
        or p.name.endswith(
            (
                ".min.js",
                ".bundle.js",
                ".min.css",
                ".map",
                ".snap",
                ".pb.go",
                "_pb2.py",
                "_pb2_grpc.py",
                ".pb.cc",
                ".pb.h",
                ".generated.ts",
            )
        )
        or size > (2 * MB if priority(path) == 0 else 350 * 1024)
    )


def quiet(*args, **kwargs):
    pass


def pack(entries, repo, commit, cap=PACK_CAP, report=quiet):
    skipped, truncated, blocks, files = [], [], {}, {}
    total = 0
    ordered = sorted(entries, key=lambda e: (priority(e[0]), e[0]))
    report(f"Indexing files · {len(ordered):,} to check.", total=len(ordered), scanned=0)
    next_report = time.monotonic() + 0.5
    for index, (path, size, read) in enumerate(ordered):
        if time.monotonic() >= next_report:
            report(
                f"Checked {index:,}/{len(ordered):,} files · {len(files):,} included · {total:,} estimated tokens.",
                lifecycle="files",
                scanned=index,
                included=len(files),
                tokens=total,
            )
            next_report = time.monotonic() + 0.5
        valid_path(path)
        if excluded(path, size):
            skipped.append(path)
            continue
        data = read()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            skipped.append(path)
            continue
        if re.search(r"[\x00-\x08\x0e-\x1f]", text) or not text.strip():
            skipped.append(path)
            continue
        lines = text.replace("\r\n", "\n").replace("\r", "\n").removesuffix("\n").split("\n")
        if len(lines) * 4 > cap - total:
            truncated.append(path)
            continue
        width = max(4, len(str(len(lines))))
        block = f"=== FILE: {path} (L1-L{len(lines)}) ===\n" + "".join(
            f"{i:0{width}} | {line}\n" for i, line in enumerate(lines, 1)
        )
        cost = count(path + "\n" + block)
        if total + cost > cap:
            truncated.append(path)
            continue
        total += cost
        files[path], blocks[path] = lines, block
    report(
        f"Checking the final context budget · {len(files):,} included.",
        scanned=len(ordered),
        included=len(files),
    )
    while files:
        tree = "\n".join(sorted(files))
        n = sum(map(len, files.values()))
        header = f"# REPOSITORY SNAPSHOT\nrepo: {repo}\ncommit: {commit}\nfiles_included: {len(files)}\nfiles_omitted: {len(skipped) + len(truncated)}\ntotal_lines: {n}\n\n## FILE TREE\n{tree}\n\n## SOURCE FILES\n"
        prefix = header + "".join(blocks[p] for p in sorted(files))
        tokens = count(prefix)
        if tokens <= cap:
            return Packed(
                prefix,
                files,
                dict(
                    repo=repo,
                    commit=commit,
                    files_included=len(files),
                    files_omitted=len(skipped) + len(truncated),
                    total_lines=n,
                    tokens=tokens,
                    truncated_files=truncated,
                    excluded_files=skipped,
                    tree=sorted(files),
                ),
            )
        truncated.append(files.popitem()[0])
    raise InputError("No readable source files fit the context budget.")


def from_zip(raw, name, cap=PACK_CAP, report=quiet):
    size = f"{len(raw):,} bytes" if len(raw) < 1024 else f"{len(raw) / 1024:,.1f} KiB"
    report(f"Validating ZIP ({size}) and expanded size.")
    if len(raw) > ZIP_LIMIT:
        raise InputError("ZIP exceeds 50 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.filelist) > 30000 or sum(i.file_size for i in z.filelist) > 250 * MB:
                raise InputError("Archive exceeds 250 MB expanded or 30,000 entries.")
            entries = {}
            for i in z.filelist:
                path = i.orig_filename.removesuffix("/")
                valid_path(path)
                if i.flag_bits & 1 or stat.S_ISLNK(i.external_attr >> 16) or path in entries:
                    raise InputError("Encrypted, linked or duplicate ZIP entry.")
                if not i.is_dir():
                    entries[path] = (path, i.file_size, lambda item=i: z.read(item))
            label = re.sub(r"[^a-zA-Z0-9_.-]", "_", Path(name).stem)[:100]
            return pack(
                entries.values(), label or "upload", hashlib.sha256(raw).hexdigest()[:10], cap, report
            )
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as exc:
        raise InputError("Invalid or unsupported ZIP file.") from exc


def github(url, branch=""):
    m = re.fullmatch(r"https://github\.com/([a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100})/?", url)
    if not m or m[1].removesuffix(".git").split("/")[-1] in ("", ".", ".."):
        raise InputError("Use https://github.com/owner/repository.")
    if branch and (not re.fullmatch(r"[\w][\w./-]{0,199}", branch) or ".." in branch):
        raise InputError("Invalid branch name.")
    return m[1].removesuffix(".git")


def disk_usage(root):
    size = 0
    for folder, _, names in os.walk(root):
        for name in names:
            try:
                size += os.lstat(os.path.join(folder, name)).st_size
            except FileNotFoundError:
                continue
    return size


def from_github(url, branch="", report=quiet):
    repo = github(url, branch)
    report("Checking GitHub address and branch.")
    addresses = [
        ipaddress.ip_address(r[4][0])
        for r in socket.getaddrinfo("github.com", 443, type=socket.SOCK_STREAM)
    ]
    if not addresses or not all(a.is_global for a in addresses):
        raise InputError("GitHub resolved to a non-public address.")
    address = next((str(a) for a in addresses if a.version == 4), f"[{addresses[0]}]")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR"}
    }
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="https",
    )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        cmd = [
            "git",
            "-c",
            "http.followRedirects=false",
            "-c",
            f"http.curloptResolve=github.com:443:{address}",
            "-c",
            "core.symlinks=false",
            "clone",
            "--depth",
            "1",
            "--single-branch",
            "--filter=blob:none",
        ]
        if branch:
            cmd += ["--branch", branch]
        cmd += ["--", f"https://github.com/{repo}.git", str(root)]
        report("Cloning from GitHub · 45 s timeout, 150 MiB limit.")
        deadline = time.monotonic() + 45
        next_report = time.monotonic() + 1
        proc = subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=os.name != "nt",
        )
        try:
            while proc.poll() is None:
                size = disk_usage(root)
                if time.monotonic() > deadline or size > 150 * MB:
                    raise InputError("Clone exceeded 45 seconds or 150 MB.")
                if time.monotonic() >= next_report:
                    report(f"Cloning · {size / MB:.1f} MiB on disk.", lifecycle="clone")
                    next_report = time.monotonic() + 1
                time.sleep(0.15)
        finally:
            if proc.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        if proc.returncode or disk_usage(root) > 150 * MB:
            raise InputError("Clone failed. Check the public repository, size and branch.")

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root, env=env, timeout=10).decode()

        report("Clone complete. Reading tracked files.")
        entries = []
        for item in git("ls-files", "-s", "-z").split("\0"):
            if not item.startswith("100"):
                continue
            path = item.split("\t", 1)[1]
            valid_path(path)
            p = root / path
            if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root.resolve()):
                entries.append((path, p.stat().st_size, p.read_bytes))
        return pack(entries, repo, git("rev-parse", "--short", "HEAD").strip(), report=report)
