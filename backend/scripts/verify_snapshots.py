import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import DATA
from app.repo_packer import valid_path
from app.semgrep_compiler import bundle, cli_environment
from app.snapshot_checks import SnapshotError, load_snapshot, require
from app.static_graph import JS_EXT, static_edges


def check_sources(run, source_root):
    """Compare every stored primary and related window with the local pinned source."""
    commit = run["manifest"]["commit"]
    require(re.fullmatch("[a-f0-9]{7,40}", commit), "Invalid commit")
    root = (source_root / commit).resolve()
    require(root.is_relative_to(source_root.resolve()), "Invalid source folder")
    originals = {}
    windows = 0
    for finding in run["findings"]:
        for name, saved in finding["sources"].items():
            valid_path(name)
            source = (root / name).resolve()
            require(source.is_relative_to(root) and source.is_file(), "Missing pinned file")
            if source not in originals:
                originals[source] = source.read_text(encoding="utf-8-sig").removesuffix("\n").split("\n")
            start = saved["start"] - 1
            lines = saved["code"].split("\n")
            require(
                originals[source][start : start + len(lines)] == lines,
                "Source window differs from pinned file",
            )
            windows += 1
    print("PASS", windows, "windows matched", len(originals), "source files")
    return root


def check_imports(run, root):
    files = {}
    for name in run["manifest"]["tree"]:
        if not name.endswith((*JS_EXT, ".py", ".pyi", ".go", ".rs")) and Path(name).name != "go.mod":
            continue
        valid_path(name)
        source = (root / name).resolve()
        require(source.is_relative_to(root) and source.is_file(), "Missing import source")
        files[name] = source.read_text(encoding="utf-8-sig").removesuffix("\n").split("\n")
    actual = {(e["source_file"], e["target_file"]) for e in static_edges(files)}
    saved = {
        (e["source_file"], e["target_file"])
        for e in run["dependency_edges"]
        if e["edge_source"] in ("both", "static_import")
    }
    require(actual == saved, "Static imports differ from pinned source")
    print("PASS", len(actual), "static imports reproduced")


def check_matches(run, source_root):
    """Test each rule against its cited file. Work on copies, outside the checkout."""
    root = check_sources(run, source_root)
    check_imports(run, root)
    exe = shutil.which("semgrep")
    require(exe, "Install Semgrep to test rule matches")
    rules = run["semgrep_rules"]
    with TemporaryDirectory() as d:
        directory = Path(d)
        (directory / "rules.yml").write_text(bundle(rules), encoding="utf8")
        expected = []
        for i, f in enumerate(run["findings"]):
            rule = rules.get(f["id"])
            if not rule or not rule["validation_method"]:
                continue
            source = (root / f["file_path"]).resolve()
            require(source.is_relative_to(root) and source.is_file(), "Missing pinned file")
            require(re.fullmatch(r"\.[a-zA-Z0-9]+", source.suffix), "Expected a file extension")
            name = f"example{i}{source.suffix}"
            shutil.copyfile(source, directory / name)
            expected.append((rule["rule_id"], name, f["start_line"], f["end_line"]))
        result = subprocess.run(
            [exe, "--config", "rules.yml", "--json", "."],
            cwd=d,
            env=cli_environment(),
            capture_output=True,
            timeout=120,
        )
        require(result.returncode == 0, "Semgrep execution failed")
        output = json.loads(result.stdout)
        require(not output["errors"], "Semgrep reported diagnostics")
        for rule, name, start, end in expected:
            require(
                any(
                    m["check_id"] == rule
                    and m["path"] == name
                    and m["start"]["line"] <= end
                    and m["end"]["line"] >= start
                    for m in output["results"]
                ),
                "A rule missed the cited range",
            )
        print("PASS", len(expected), "rules matched original cited ranges")


def benchmarks(reports):
    print(
        "| Repository @ commit | Packed tokens | Cache | TTFT | Findings (1 / consensus) | Judge rejected | Verified (1 / consensus) | Static / trace / both | CI rules | Est. USD (1 / consensus) |"
    )
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for r in sorted(reports, key=lambda r: r["manifest"]["tokens"]):
        m, t, a = r["manifest"], r["telemetry"], r["ablation_metrics"]
        edges = " / ".join(
            str(sum(e["edge_source"] == kind for e in r["dependency_edges"]))
            for kind in ("static_import", "finding_trace", "both")
        )
        rules = sum(bool(v["validation_method"]) for v in r["semgrep_rules"].values())
        rate = a["baseline_evidence_verified_pct"]
        baseline_verified = "—" if rate is None else f"{rate}%"
        print(
            f"| {m['repo']} @ `{m['commit']}` | {m['tokens']:,} | {t['cache_hit']}% | {t['ttft']:.2f}s | "
            f"{a['baseline_finding_count']} / {a['consensus_finding_count']} | {a['pass4_rejected_false_positives']} ({a['rejection_rate_pct']}%) | "
            f"{baseline_verified} / {t['verified_pct']}% | {edges} | {rules} | "
            f"${a['baseline_est_cost_usd']:.6f} / ${t['cost']:.6f} |"
        )


def verify_folder(folder, table=False, source_root=None):
    failed = False
    loaded = []
    for path in sorted(folder.glob("*.json")):
        try:
            r = load_snapshot(path)
            if source_root:
                check_matches(r, source_root)
        except Exception as exc:
            print(
                "FAIL",
                path.name,
                type(exc).__name__,
                str(exc) if isinstance(exc, SnapshotError) else "Invalid snapshot",
            )
            failed = True
            continue
        loaded.append(r)
        print(
            "PASS",
            path.name,
            r["manifest"]["tokens"],
            "tokens",
            r["telemetry"]["verified_pct"],
            "% verified",
        )
    counts = sorted(r["manifest"]["tokens"] for r in loaded)
    bands = [(40000, 150000), (350000, 900000), (1400000, 2400000)]
    if (
        len({r["run_id"] for r in loaded}) != 3
        or len(counts) != 3
        or not all(lo <= n <= hi for n, (lo, hi) in zip(counts, bands))
    ):
        print("FAIL Expected three distinct live snapshots in the small, medium and large token bands.")
        failed = True
    if table and not failed:
        benchmarks(loaded)
    return not failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, default=DATA / "snapshots")
    parser.add_argument("--table", action="store_true")
    parser.add_argument(
        "--source-root",
        type=Path,
        help="Recheck windows, imports and Semgrep matches against checkouts under <folder>/<commit>/",
    )
    args = parser.parse_args()
    sys.exit(0 if verify_folder(args.dir, args.table, args.source_root) else 1)
