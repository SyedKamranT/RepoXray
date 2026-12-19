"""One paired measurement; judge rejections are model judgments, not ground truth."""

import time

from . import prompts
from .evidence_verifier import verify
from .orchestrator import metrics
from .schemas import Candidate, Strict, schema
from .subq_client import SubQEngine


class Baseline(Strict):
    summary: str
    findings: list[Candidate]


BASELINE_SCHEMA = schema(Baseline)
BASELINE_TASK = """Review the repository once. Check defensive configuration and documented
trust-boundary hygiene, runtime logic/concurrency, and architecture or API drift
together. Recommend concrete remediation. Only report supported ordinary failures.
Return at most 30 candidates with exact paths, 1-based inclusive line ranges,
related_files, and verbatim excerpts. An empty list is valid."""


def compare(run, baseline, files, usage, baseline_s, consensus_s):
    t = run["telemetry"]
    findings = run["findings"]
    rejected = len(run["rejected_candidates"])
    candidates = t["candidate_count"]
    verified = sum(verify(f, files)[0] for f in baseline)
    return dict(
        baseline_finding_count=len(baseline),
        consensus_finding_count=len(findings),
        pass4_rejected_false_positives=rejected,
        rejection_rate_pct=round(100 * rejected / candidates, 2) if candidates else None,
        agreement_breakdown={
            name: sum(f["agreement_count"] == n for f in findings)
            for n, name in enumerate(("one_of_three", "two_of_three", "three_of_three"), 1)
        },
        baseline_evidence_verified_pct=round(100 * verified / len(baseline), 1) if baseline else None,
        consensus_evidence_verified_pct=t["verified_pct"],
        snap_flagged_for_human_review_count=sum(f["needs_human_review"] for f in findings),
        cache_hit_ratio_pct=t["cache_hit"],
        baseline_latency_s=round(baseline_s, 3),
        consensus_latency_s=round(consensus_s, 3),
        baseline_usage=usage,
        baseline_est_cost_usd=metrics({**usage, "snap_tokens": 0})["cost"],
        consensus_est_cost_usd=t["cost"],
    )


async def measure(run, packed, key, consensus_s):
    started = time.monotonic()
    engine = SubQEngine(key)
    try:
        response = await engine.analyze_long_context(
            instructions=prompts.SHARED,
            user_input=packed.prefix + "\n\nEND SNAPSHOT\n" + BASELINE_TASK + prompts.COMPACT,
            cache_key="repoxray:" + run["run_id"],
            json_schema=BASELINE_SCHEMA,
            schema_name="baseline",
            max_output_tokens=131072,
            reasoning_effort="high",
        )
        baseline = Baseline.model_validate(response["parsed"]).model_dump()["findings"]
    finally:
        await engine.close()
    return compare(
        run, baseline, packed.files, response["usage"], time.monotonic() - started, consensus_s
    )
