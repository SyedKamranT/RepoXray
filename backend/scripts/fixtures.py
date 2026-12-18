"""Rebuild the offline gallery from local, pinned checkouts."""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import DATA
from app.exporters import public
from app.mock_provider import example
from app.orchestrator import audit


async def save(slug, p):
    files = p.files
    fixtures = []

    def add(*args):
        fixtures.append(example(files, *args))

    if slug == "fastapi":
        add(
            "fastapi/encoders.py",
            81,
            "Precision loss when encoding fractional decimals",
            "Converting a high-precision Decimal to a binary float can change its value before JSON serialization. This matters for clients that require exact amounts.",
            "Use a custom string encoder for exact amounts and test round trips. Preserve the public numeric default for existing clients.",
            "contract_drift",
            "high",
            3,
            ["fastapi/routing.py", "fastapi/responses.py"],
        )
        add(
            "fastapi/routing.py",
            1332,
            "Route construction depends on ambient context",
            "The route handler consults a context variable when resolving the effective route. Direct calls outside that context may select different configuration.",
            "Pass the effective context explicitly through a new hook. Compare nested and direct route registration.",
            "concurrency",
            "medium",
            2,
            ["fastapi/applications.py"],
        )
        add(
            "fastapi/encoders.py",
            85,
            "Bytes encoder assumes UTF-8 input",
            "The default decoder raises for arbitrary binary values. Applications that expose binary fields need a documented encoding.",
            "Document the UTF-8 requirement and use an explicit Base64 encoder in applications handling binary content.",
            "logic",
            "medium",
            3,
            ["fastapi/routing.py"],
            '    bytes: lambda o: o.decode("utf-8"),  # Binary payloads need a custom encoder.',
        )
        add(
            "fastapi/telemetry/_runtime.py",
            40,
            "Cleanup diagnostics omit the component type",
            "The cleanup loop reports the same message for each component. Multiple failures are difficult to distinguish.",
            "Include the component type alongside the traceback.",
            "reliability",
            "low",
            1,
            ["fastapi/telemetry/_api.py"],
            '            logger.exception("FastAPI telemetry cleanup failed for %s", type(component).__name__)',
        )
    elif slug == "hono":
        add(
            "src/helper/streaming/stream.ts",
            40,
            "Stream cleanup finishes outside the callback",
            "The helper calls an async close method without waiting for writer shutdown. Finalization can still be running when the enclosing task finishes.",
            "Await close in the cleanup block and test delayed writers.",
            "concurrency",
            "medium",
            3,
            ["src/utils/stream.ts", "src/helper/streaming/sse.ts"],
            "      await stream.close()",
        )
        add(
            "src/jsx/dom/server.ts",
            27,
            "Render options accepted but ignored",
            "The synchronous renderer accepts an options object but warns instead of applying it. The current warning does not identify the renderer.",
            "Name the unsupported API in diagnostics and narrow the options type in the next major version.",
            "contract_drift",
            "medium",
            2,
            ["src/jsx/dom/client.ts", "src/jsx/dom/server.test.tsx"],
            "    console.warn('renderToString options are not supported yet')",
        )
        add(
            "src/middleware/language/language.ts",
            235,
            "Language cache failures can pass silently",
            "A failed cache write is only visible when debugging is enabled. This may be the intended fallback.",
            "Confirm the fallback with maintainers and consider a configurable diagnostic callback.",
            "reliability",
            "low",
            1,
            ["src/middleware/language/index.test.ts"],
        )
    else:
        add(
            "mode.go",
            77,
            "Mode state published in two independent writes",
            "Concurrent SetMode calls can interleave the numeric mode and its display name. This matters only when an application changes modes concurrently.",
            "Keep mode changes in startup or derive both representations from one atomic value.",
            "concurrency",
            "medium",
            3,
            ["mode_test.go", "debug.go"],
        )
        add(
            "logger.go",
            312,
            "Writer errors discarded by request logging",
            "A failing output writer can drop log entries without informing the application.",
            "Provide an optional write error callback separate from the failing output stream.",
            "reliability",
            "medium",
            2,
            ["logger_test.go", "context.go"],
        )
        add(
            "context.go",
            314,
            "Typed getter hides a mismatched value",
            "A failed type assertion returns the zero value. Callers can confuse a missing value with a legitimate zero.",
            "Document this behavior and use Get with a checked assertion where the distinction matters.",
            "contract_drift",
            "low",
            1,
            ["context_test.go"],
            "\t\tres, _ = val.(T) // A type mismatch returns the zero value of T.",
        )

    async def silent(*args, **kwargs):
        pass

    run = await audit("demo-" + slug, lambda: p, None, silent, mock=True, fixtures=fixtures, delay=0)
    print(slug, [(f["match"], bool(f["fix_diff"])) for f in run["findings"]])
    folder = DATA / "snapshots"
    folder.mkdir(exist_ok=True, parents=True)
    with (folder / (slug + ".json")).open("x", encoding="utf-8") as out:
        json.dump({**public(run), "showcase": True}, out, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    import subprocess

    from app.repo_packer import pack

    for slug, repo, commit in [
        ("fastapi", "fastapi/fastapi", "be15411"),
        ("gin", "gin-gonic/gin", "c46982b"),
        ("hono", "honojs/hono", "aa9467b"),
    ]:
        root = Path(sys.argv[1]) / slug
        paths = (
            subprocess.check_output(["git", "ls-tree", "-r", "--name-only", commit], cwd=root)
            .decode()
            .splitlines()
        )
        entries = [
            (p, (root / p).stat().st_size, (root / p).read_bytes)
            for p in paths
            if (root / p).is_file() and not (root / p).is_symlink()
        ]
        asyncio.run(save(slug, pack(entries, repo, commit)))
