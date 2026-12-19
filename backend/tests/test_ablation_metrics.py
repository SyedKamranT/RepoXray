import pytest

from app.ablation import BASELINE_SCHEMA, compare
from app.orchestrator import metrics
from app.semgrep_compiler import RULE_SCHEMA
from app.snapshot_checks import inspect_values


def test_paired_metrics():
    usage = dict(
        input_tokens=1_000_000, cached_tokens=500_000, output_tokens=100_000, reasoning_tokens=8000
    )
    t = metrics({**usage, "snap_tokens": 100_000, "candidate_count": 4, "verified_pct": 100})
    run = dict(
        telemetry=t,
        findings=[dict(agreement_count=n, needs_human_review=n == 1) for n in (1, 2, 3)],
        rejected_candidates=[{}],
    )
    valid = dict(
        file_path="a.py", verbatim_excerpt="correct", start_line=1, end_line=1, related_files=[]
    )
    data = compare(run, [valid, {**valid, "start_line": 3}], {"a.py": ["correct"]}, usage, 2.1234, 8.4)
    assert data["baseline_finding_count"] == 2 and data["consensus_finding_count"] == 3
    assert data["pass4_rejected_false_positives"] == 1 and data["rejection_rate_pct"] == 25
    assert data["agreement_breakdown"] == dict(three_of_three=1, two_of_three=1, one_of_three=1)
    assert (
        data["baseline_evidence_verified_pct"] == 50 and data["consensus_evidence_verified_pct"] == 100
    )
    assert data["snap_flagged_for_human_review_count"] == 1 and data["cache_hit_ratio_pct"] == 50
    assert data["baseline_est_cost_usd"] == 0.105 and data["consensus_est_cost_usd"] == 0.109
    assert data["baseline_latency_s"] == 2.123 and data["consensus_latency_s"] == 8.4
    assert compare(run, [], {}, usage, 1, 2)["baseline_evidence_verified_pct"] is None


@pytest.mark.parametrize("schema", [BASELINE_SCHEMA, RULE_SCHEMA])
def test_contract(schema):
    def check(node):
        if node["type"] == "object":
            assert node["additionalProperties"] is False
            assert set(node["properties"]) == set(node["required"])
            for child in node["properties"].values():
                check(child)
        if node["type"] == "array":
            check(node["items"])

    assert schema["type"] == "object"
    check(schema)


@pytest.mark.parametrize(
    "bad",
    [
        {"mode": "fake"},
        {"is_mock": True},
        {"mock": 1},
        {"mode": "simulated"},
        {"sources": ["sk-" + "x" * 24]},
        {"text": "api_key=" + "x" * 22},
    ],
)
def test_publish_guard(bad):
    with pytest.raises(ValueError):
        inspect_values({"nested": [bad]})
