import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ablation import measure
from app.config import KEY, MOCK
from app.exporters import public
from app.main import error_message
from app.orchestrator import audit
from app.repo_packer import from_github
from app.semgrep_compiler import InvalidRule, compile_rule
from app.snapshot_checks import inspect_values
from app.subq_client import OutputLimit


def save(path, data):
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    if KEY and KEY in text:
        raise ValueError("Credential in output")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".partial")
    temp.write_text(text + "\n", encoding="utf-8", newline="\n")
    temp.replace(path)


async def generate(repo, out, args):
    label = repo.split("/")[-1]

    def report(*values):
        print(label, *values, flush=True)

    async def emit(event, **data):
        if event in ("stage_started", "pass_completed") or data.get("wait_s"):
            report(data["stage"], data["message"])

    if out.exists():
        raise ValueError("Output already exists")
    packed = await asyncio.to_thread(from_github, repo, args.branch)
    prefix_digest = hashlib.sha256(packed.prefix.encode()).hexdigest()
    report(packed.manifest["commit"], packed.manifest["tokens"], "tokens")
    cache = args.checkpoint_dir / (out.stem + ".private") if args.checkpoint_dir else None
    if cache and cache.exists():
        state = json.loads(cache.read_text(encoding="utf-8"))
        run, elapsed = state["run"], state["elapsed"]
        # Initial checkpoints recorded only the commit and full packing manifest.
        if "prefix_sha256" not in state:
            report("Legacy checkpoint: checking commit and manifest before upgrading.")
        if (
            run["manifest"] != packed.manifest
            or run["mode"] != "live"
            or state.get("prefix_sha256", prefix_digest) != prefix_digest
        ):
            raise ValueError("Mismatch with checkpoint")
    else:
        start = time.monotonic()
        run = await audit("show-" + uuid4().hex, lambda: packed, KEY, emit, extra_headroom=True)
        elapsed = time.monotonic() - start

    def checkpoint():
        if cache:
            save(cache, dict(run=run, elapsed=elapsed, prefix_sha256=prefix_digest))

    checkpoint()
    if args.with_ablation and "ablation_metrics" not in run:
        report("Measuring baseline")
        run["ablation_metrics"] = await measure(run, packed, KEY, elapsed)
        checkpoint()
    rules = run.setdefault("semgrep_rules", {})
    order = ["critical", "high", "medium", "low"]
    for f in sorted(run["findings"], key=lambda f: order.index(f["severity"])):
        if args.compile_top_semgrep <= 0:
            break
        if sum(bool(r["validation_method"]) for r in rules.values()) >= args.compile_top_semgrep and f[
            "severity"
        ] not in ("critical", "high"):
            break
        if not f["evidence_verified"] or f["id"] in rules:
            continue
        report("Compiling", f["id"])
        try:
            rules[f["id"]] = await compile_rule(run, f, KEY)
        except (InvalidRule, OutputLimit) as exc:
            report("Rejected:", str(exc))
            continue
        checkpoint()
    payload = {**public(run), "showcase": True}
    inspect_values(payload)
    save(out, payload)
    report(
        out,
        len(run["findings"]),
        "findings",
        run["telemetry"]["verified_pct"],
        "% verified",
        len(rules),
        "rules",
    )


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", action="append", required=True)
    parser.add_argument("--branch", default="")
    parser.add_argument(
        "--out", required=True, type=Path, help="New JSON path or, for a batch, a directory"
    )
    parser.add_argument("--with-ablation", action="store_true")
    parser.add_argument("--compile-top-semgrep", type=int, default=0)
    parser.add_argument(
        "--checkpoint-dir",
        type=Path,
        help="Private scratch folder outside the repository. Contains response IDs.",
    )
    args = parser.parse_args()
    if not KEY or MOCK:
        sys.exit("Live mode and SUBQ_API_KEY required.")
    if any(KEY in arg for arg in sys.argv[1:]):
        sys.exit("Remove credentials from command arguments.")
    if args.checkpoint_dir and args.checkpoint_dir.resolve().is_relative_to(
        Path(__file__).resolve().parents[2]
    ):
        sys.exit("Use a private checkpoint folder outside the project.")
    outputs = [
        args.out / (r.split("/")[-1] + ".json") if len(args.repo) > 1 or args.out.is_dir() else args.out
        for r in args.repo
    ]
    if len(set(outputs)) != len(outputs) or any(o.exists() or o.suffix != ".json" for o in outputs):
        sys.exit("Require distinct new JSON output paths.")
    results = await asyncio.gather(
        *(generate(repo, out, args) for repo, out in zip(args.repo, outputs, strict=True)),
        return_exceptions=True,
    )
    for repo, result in zip(args.repo, results, strict=True):
        if isinstance(result, Exception):
            print(repo, type(result).__name__, error_message(result))
    if any(isinstance(r, BaseException) for r in results):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
