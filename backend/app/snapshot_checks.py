"""Offline publication checks. Never include source text or secret values in errors."""

import json
import re

from . import config as cfg
from .evidence_verifier import verify
from .orchestrator import metrics
from .schemas import SPECIALISTS
from .semgrep_compiler import bundle, parse_rule
from .snap_calibrator import validate_distributions

SECRET = re.compile(
    r"""(?ix)
    -----BEGIN[ ](?:[A-Z0-9]+[ ])*PRIVATE[ ]KEY-----
    | \b(?:AKIA|ASIA)[A-Z0-9]{16}\b
    | \b(?:gh[pousr]_|github_pat_|sk[-_]|subq[-_]|sq[-_](?:live[-_])?|xox[baprs]-|AIza)[A-Za-z0-9_-]{16,}
    | \bBearer\s+[A-Za-z0-9._~+/=-]{16,}
    | \beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}
    | \b(?:subq_api_key|api[-_]?key|access[-_]?token|secret(?:_key)?|client_secret|password)
        ["']?[ \t]*[:=][ \t]*["']?[A-Za-z0-9_+/=.~-]{12,}
    | \b(?:https?|postgres(?:ql)?|mysql)://[^/\s:@]+:[^/\s@]+@
    """
)


class SnapshotError(ValueError):
    """Publication error with an operator-safe, constant message."""


def require(condition, reason):
    if not condition:
        raise SnapshotError(reason)


def inspect_values(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            flag = key.lower()
            require(
                not (
                    flag in {"fake", "mock", "simulated", "is_mock", "is_fake", "is_simulated"} and value
                ),
                "Non-live flag",
            )
            if flag.endswith("mode") or flag == "provider":
                require(not re.search("mock|fake|simulated", str(value), re.I), "Non-live mode")
            require(
                not flag.endswith("response_id")
                and flag not in ("history_tokens", "subq_api_key", "api_key"),
                "Private field",
            )
            inspect_values(key)
            inspect_values(value)
    elif isinstance(obj, list):
        for value in obj:
            inspect_values(value)
    elif isinstance(obj, str):
        require(not ((cfg.KEY and cfg.KEY in obj) or SECRET.search(obj)), "Possible credential")


def check_usage(usage):
    fields = ("input_tokens", "cached_tokens", "output_tokens", "reasoning_tokens")
    require(
        all(type(usage[k]) is int and usage[k] >= 0 for k in fields)
        and usage["input_tokens"] > 0
        and usage["output_tokens"] > 0
        and usage["cached_tokens"] <= usage["input_tokens"]
        and usage["reasoning_tokens"] <= usage["output_tokens"],
        "Invalid usage",
    )


def validate_snapshot(r):
    inspect_values(r)
    require(
        r["mode"] == "live" and r["showcase"] is True and r["status"] == "completed",
        "Not a completed live showcase",
    )
    require(
        not re.search(r"\b(?:simulated|mock|fake)\b", r["executive_summary"], re.I), "Simulated summary"
    )
    t = r["telemetry"]
    manifest = r["manifest"]
    tree = set(manifest["tree"])
    require(
        manifest["tokens"] == t["tokens"]
        and 0 < t["tokens"] <= cfg.PACK_CAP
        and len(tree) == len(manifest["tree"]) == manifest["files_included"]
        and manifest["files_omitted"]
        == len(manifest["truncated_files"]) + len(manifest["excluded_files"]),
        "Invalid manifest",
    )
    require(set(t["models"]) == {cfg.SAVANT, cfg.SNAP}, "Wrong models")
    require(
        t["total_input_tokens"] == t["input_tokens"] + t["snap_tokens"]
        and min(t["input_tokens"], t["snap_tokens"]) > 0,
        "Missing usage",
    )
    require({*SPECIALISTS, "judge"} <= {p["stage"] for p in t["passes"]}, "Missing Savant pass")
    for p in t["passes"]:
        check_usage(p)
    for key in ("input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens"):
        require(t[key] == sum(p[key] for p in t["passes"]), "Inconsistent usage")
    calculated = metrics(t.copy())
    require(all(t[k] == calculated[k] for k in ("cache_hit", "cost")), "Invalid economics")
    fs = r["findings"]
    ids = {f["id"] for f in fs}
    require(len(ids) == len(fs), "Duplicate finding IDs")
    verified = set()
    for f in fs:
        votes = set(f["detected_by"])
        require(
            votes
            and votes.issubset(SPECIALISTS)
            and len(votes) == len(f["detected_by"]) == f["agreement_count"],
            "Invalid consensus votes",
        )
        require(
            set(f["sources"]) == {f["file_path"], *f["related_files"]}, "Missing source or extra window"
        )
        for path in [f["file_path"], *f["related_files"]]:
            src = f["sources"].get(path)
            require(
                path in tree and src and src["start"] >= 1 and src["code"].strip(),
                "Missing source window",
            )
        source = f["sources"][f["file_path"]]
        shift = source["start"] - 1
        lines = source["code"].split("\n")
        local = {
            **f,
            "start_line": f["start_line"] - shift,
            "end_line": f["end_line"] - shift,
            "related_files": [],
        }
        require(1 <= local["start_line"] <= local["end_line"] <= len(lines), "Citation outside window")
        ok, match = verify(local, {f["file_path"]: lines})
        require(
            ok is f["evidence_verified"] and match == f["match"],
            "Evidence flag disagrees with saved source",
        )
        if ok:
            verified.add(f["id"])
        else:
            require(f["needs_human_review"] and not f["fix_diff"], "Unverified evidence needs review")
        validate_distributions(f["probabilities"])
        require(
            all(0 <= f[k] <= 1 for k in ("is_real_bug", "false_positive_risk", "impact_confidence"))
            and all(0 <= f[k] <= 3 for k in ("impact_score", "remediation_effort"))
            and f["fix_urgency"] in f["probabilities"]["fix_urgency"],
            "Invalid calibration",
        )
    require(
        fs
        and len(verified) / len(fs) >= 0.8
        and t["verified_pct"] == round(100 * len(verified) / len(fs), 1),
        "Evidence below 80% or inconsistent",
    )
    edges = r["dependency_edges"]
    require(
        len({(e["source_file"], e["target_file"]) for e in edges}) == len(edges)
        and all(
            e["source_file"] in tree
            and e["target_file"] in tree
            and e["edge_source"] in ("static_import", "both", "finding_trace")
            and set(e["finding_ids"]).issubset(ids)
            and bool(e["finding_ids"]) == (e["edge_source"] != "static_import")
            for e in edges
        ),
        "Invalid graph",
    )
    require(any(e["edge_source"] != "finding_trace" for e in edges), "No static imports")
    a = r["ablation_metrics"]
    check_usage(a["baseline_usage"])
    n = a["baseline_finding_count"]
    require(
        type(n) is int
        and 0 <= n <= 30
        and a["baseline_evidence_verified_pct"]
        in ({round(100 * i / n, 1) for i in range(n + 1)} if n else {None}),
        "Invalid baseline verification rate",
    )
    expected_votes = {
        name: sum(f["agreement_count"] == n for f in fs)
        for n, name in enumerate(("one_of_three", "two_of_three", "three_of_three"), 1)
    }
    require(
        t["candidate_count"] > 0
        and a["baseline_latency_s"] > 0
        and a["consensus_latency_s"] > 0
        and a["consensus_finding_count"] == len(fs)
        and a["consensus_evidence_verified_pct"] == t["verified_pct"]
        and a["cache_hit_ratio_pct"] == t["cache_hit"]
        and a["consensus_est_cost_usd"] == t["cost"]
        and a["pass4_rejected_false_positives"] == len(r["rejected_candidates"])
        and a["rejection_rate_pct"]
        == round(100 * len(r["rejected_candidates"]) / t["candidate_count"], 2)
        and a["agreement_breakdown"] == expected_votes
        and a["snap_flagged_for_human_review_count"] == sum(f["needs_human_review"] for f in fs)
        and a["baseline_est_cost_usd"] == metrics({**a["baseline_usage"], "snap_tokens": 0})["cost"],
        "Invalid ablation",
    )
    for fid, rule in r["semgrep_rules"].items():
        require(fid in verified, "Rule lacks verified citation")
        if rule["enforceability"] == "manual_only":
            require(not rule["yaml_content"] and not rule["validation_method"], "Invalid manual rule")
            continue
        doc = parse_rule(rule["yaml_content"])
        require(
            rule["validation_method"] in ("semgrep_cli", "yaml_schema_check")
            and doc["id"] == rule["rule_id"]
            and doc["languages"] == [rule["language"]]
            and doc["message"] == rule["message"]
            and doc["severity"] == rule["severity"],
            "Invalid CI rule",
        )
    require(
        sum(bool(rule["validation_method"]) for rule in r["semgrep_rules"].values()) >= 3,
        "Expected at least three executable CI rules",
    )
    bundle(r["semgrep_rules"])


def load_snapshot(path):
    raw = path.read_text(encoding="utf-8")
    require(not cfg.KEY or cfg.KEY not in raw, "Possible credential")
    data = json.loads(raw)
    validate_snapshot(data)
    return data
