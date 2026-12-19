from copy import deepcopy

import pytest

from app.config import ROOT
from app.snapshot_checks import SnapshotError, load_snapshot, validate_snapshot
from scripts.verify_snapshots import check_sources


@pytest.fixture(scope="module")
def example():
    return load_snapshot(ROOT / "data/snapshots/gin.json")


@pytest.mark.parametrize(
    "field,value", [("total_input_tokens", 0), ("models", ["subq-savant-1.4"]), ("verified_pct", 79.9)]
)
def test_metrics_tampering(example, field, value):
    report = deepcopy(example)
    report["telemetry"][field] = value
    with pytest.raises(SnapshotError):
        validate_snapshot(report)


def test_source_and_secret_tampering(example):
    report = deepcopy(example)
    report["findings"][0]["sources"] = {}
    with pytest.raises(SnapshotError, match="Missing source"):
        validate_snapshot(report)
    report = deepcopy(example)
    report["findings"][0]["sources"]["extra"] = "ghp_" + "Z" * 36
    with pytest.raises(SnapshotError, match="credential"):
        validate_snapshot(report)


def test_pinned_window(tmp_path):
    root = tmp_path / "abc1234"
    root.mkdir()
    (root / "x.py").write_bytes(b"before\r\noriginal\r\nafter\r\n")
    window = {"start": 2, "code": "original\nafter"}
    report = {"manifest": {"commit": root.name}, "findings": [{"sources": {"x.py": window}}]}
    assert check_sources(report, tmp_path) == root.resolve()
    window["start"] = 1
    with pytest.raises(SnapshotError, match="differs"):
        check_sources(report, tmp_path)


def test_reject_incomplete_rules(example):
    report = deepcopy(example)
    report["semgrep_rules"] = dict(list(report["semgrep_rules"].items())[:2])
    with pytest.raises(SnapshotError, match="three executable"):
        validate_snapshot(report)


@pytest.mark.parametrize(
    "key,value", [("baseline_evidence_verified_pct", 102), ("baseline_finding_count", -1)]
)
def test_reject_impossible_baseline(example, key, value):
    report = deepcopy(example)
    report["ablation_metrics"][key] = value
    with pytest.raises(SnapshotError, match="baseline"):
        validate_snapshot(report)


def test_reject_unlinked_trace(example):
    report = deepcopy(example)
    report["dependency_edges"][0]["finding_ids"] = ["unknown"]
    with pytest.raises(SnapshotError, match="Invalid graph"):
        validate_snapshot(report)


def test_gallery_integrity():
    reports = [load_snapshot(p) for p in (ROOT / "data/snapshots").glob("*.json")]
    assert len({r["run_id"] for r in reports}) == 3
    assert all(
        sum(bool(v["validation_method"]) for v in r["semgrep_rules"].values()) >= 3 for r in reports
    )
