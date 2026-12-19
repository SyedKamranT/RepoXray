import asyncio
import json
from datetime import datetime, timezone

from . import config as cfg
from . import prompts
from .evidence_verifier import safe_patch, verify
from .mock_provider import mock_review, mock_score
from .repo_packer import count
from .schemas import JUDGE_SCHEMA, PASS_SCHEMA, SPECIALISTS, Consensus, PassFindings
from .snap_calibrator import QUESTIONS, calibrate, state_for
from .static_graph import merge_edges
from .subq_client import OutputLimit, ProviderError, SubQEngine, specialists


class ReviewLimit(ProviderError):
    def __init__(self, stage, completed):
        label = {
            "security": "Configuration",
            "logic_concurrency": "Concurrency",
            "architecture_drift": "Architecture",
            "judge": "Consensus judge",
        }[stage]
        super().__init__(
            f"{label} reached the shared reasoning and answer limit twice. "
            "Consensus was not completed. Try a ZIP with fewer files."
        )
        self.completed = completed


def metrics(t):
    total = t["input_tokens"]
    cached = t["cached_tokens"]
    t["cache_hit"] = round(100 * cached / max(1, total), 1)
    t["cost"] = round(
        (
            (total - cached) * cfg.INPUT_PRICE
            + cached * cfg.CACHE_PRICE
            + t["output_tokens"] * cfg.OUTPUT_PRICE
            + t["snap_tokens"] * cfg.SNAP_PRICE
        )
        / 1_000_000,
        6,
    )
    return t.copy()


def excerpts(f, files):
    snippets = {}
    for path in [f["file_path"], *f["related_files"]]:
        if path not in files or path in snippets:
            continue
        lines = files[path]
        a, b = (f["start_line"], f["end_line"]) if path == f["file_path"] else (1, 1)
        if not 1 <= a <= b <= len(lines):
            a = b = 1
        i = max(0, a - 61)
        snippets[path] = dict(start=i + 1, code="\n".join(lines[i : b + 60]))
    return snippets


async def audit(
    run_id, loader, key, emit, *, mock=False, fixtures=None, delay=0.32, extra_headroom=False
):
    await emit("stage_started", stage="pack", message="Preparing repository snapshot.")
    try:
        async with asyncio.timeout(300):
            packed = await asyncio.to_thread(loader)
    except TimeoutError as exc:
        raise ProviderError(
            "Packing exceeded five minutes. Try a smaller ZIP or exclude generated files."
        ) from exc
    protected = {s for s in (key, cfg.KEY) if s}
    if any(
        secret in packed.prefix or secret in json.dumps(packed.manifest, ensure_ascii=False)
        for secret in protected
    ):
        raise ProviderError("Remove API credentials from the repository before review.")
    manifest = packed.manifest
    tokens = manifest["tokens"]
    included = manifest["files_included"]
    omitted = manifest["files_omitted"]
    await emit(
        "stage_completed",
        stage="pack",
        message=f"Packed {included:,} {'file' if included == 1 else 'files'} · {omitted:,} omitted · {tokens:,} estimated tokens.",
        counts=dict(tokens=tokens, included=included, omitted=omitted, lines=manifest["total_lines"]),
    )
    t = dict(
        tokens=tokens,
        input_tokens=0,
        cached_tokens=0,
        output_tokens=0,
        reasoning_tokens=0,
        snap_tokens=0,
        ttft=None,
        verified_pct=None,
        cache_warming=(not mock and tokens >= cfg.CACHE_MIN) or tokens > cfg.WARM,
    )
    await emit("telemetry_update", telemetry=metrics(t), repo=manifest["repo"])
    engine = None if mock else await asyncio.to_thread(SubQEngine, key)
    offline = mock_review(packed, fixtures) if mock else []
    stages = (*SPECIALISTS, "judge")
    usage = []
    completed = {}

    def record_usage(stage, values):
        for k, v in values.items():
            t[k] += v
        usage.append(dict(stage=stage, **values))

    async def run(i, results=None):
        stage = stages[i]
        message = "Reviewing the snapshot."
        if i == 0 and t["cache_warming"]:
            message = (
                "Large snapshot. Running one specialist at a time to stay within the in-flight token limit."
                if tokens * 2 > cfg.IN_FLIGHT
                else "Warming the prompt cache before starting the other specialists."
            )
        if i == 3:
            message = f"Reviewing {sum(len(p['findings']) for p in results)} candidates from three specialists."
        await emit("stage_started", stage=stage, message=message)

        async def notify(message, wait_s=None):
            await emit("stage_progress", stage=stage, message=message, wait_s=wait_s)

        async def progress(event, chars):
            await emit(
                "stage_progress",
                stage=stage,
                lifecycle=event,
                characters=chars,
                message=f"Receiving structured output · {chars:,} {'character' if chars == 1 else 'characters'}."
                if chars
                else "Reasoning complete. Waiting for the answer.",
            )

        if mock:
            await asyncio.sleep(delay)
            await progress("response.output_item.done", 0)
            out = count(json.dumps(offline[i]))
            data = dict(
                parsed=offline[i],
                ttft=1.6 if not i else 0.8,
                response_id=None,
                usage=dict(
                    input_tokens=tokens + 500,
                    cached_tokens=int(tokens * 0.96) if i else 0,
                    output_tokens=out * 2,
                    reasoning_tokens=out,
                ),
            )
        else:
            task = (prompts.JUDGE if i == 3 else prompts.PASSES[i]) + prompts.COMPACT
            suffix = (
                "Review as " + stage
                if i < 3
                else "Judge these candidates:\n" + json.dumps(results, ensure_ascii=False)
            )
            instructions = prompts.SHARED
            user_input = packed.prefix + "\n\nEND SNAPSHOT\n" + task + suffix
            for attempt in (1, 2):
                limit = 65536 if extra_headroom or i == 3 or tokens > cfg.WARM or attempt == 2 else 32768
                try:
                    data = await engine.analyze_long_context(
                        instructions=instructions,
                        user_input=user_input,
                        cache_key="repoxray:" + run_id,
                        json_schema=JUDGE_SCHEMA if i == 3 else PASS_SCHEMA,
                        schema_name="consensus_audit" if i == 3 else "pass_findings",
                        max_output_tokens=limit,
                        reasoning_effort="low" if attempt == 2 else "high",
                        progress=progress,
                        notify=notify,
                    )
                    break
                except OutputLimit as exc:
                    record_usage(f"{stage}_truncated_{attempt}", exc.usage)
                    await emit("telemetry_update", telemetry=metrics(t))
                    detail = f"Reached {limit:,} tokens shared by reasoning and answer"
                    if exc.usage["reasoning_tokens"]:
                        detail += f" · {exc.usage['reasoning_tokens']:,} reasoning tokens"
                    if attempt == 2:
                        await notify(detail + ". Retry limit reached.")
                        raise ReviewLimit(stage, completed.copy()) from None
                    await emit(
                        "stage_progress",
                        stage=stage,
                        lifecycle="output_retry",
                        message=detail
                        + ". Retrying this pass once with low effort and a shorter answer. "
                        "Completed passes are retained.",
                    )
                    instructions += prompts.RETRY_JUDGE if i == 3 else prompts.RETRY_SPECIALIST
        if protected and any(s in json.dumps(data["parsed"], ensure_ascii=False) for s in protected):
            raise ProviderError("Credential in model response. Review discarded.")
        obj = (Consensus if i == 3 else PassFindings).model_validate(data["parsed"]).model_dump()
        if i < 3 and obj["specialist"] != stage:
            raise ProviderError("Mismatched specialist response.")
        if i < 3:
            completed[stage] = obj
        record_usage(stage, data["usage"])
        if i == 0:
            t.update(ttft=data["ttft"], cache_warming=False)
        found = len(obj["findings"])
        await emit(
            "pass_completed",
            stage=stage,
            count=found,
            message=f"{found} {'finding' if found == 1 else 'findings'} · {data['usage']['output_tokens']:,} output tokens · {data['usage']['cached_tokens']:,} cached.",
            counts={"findings": found} if i == 3 else {},
        )
        await emit("telemetry_update", telemetry=metrics(t))
        return (obj, data) if i == 3 else obj

    try:
        results = await specialists(tokens, run, warm=t["cache_warming"])
        result, judge = await run(3, results)
        await emit(
            "stage_started",
            stage="verify",
            message="Matching paths, line ranges and excerpts against the snapshot.",
        )
        findings = result["findings"]
        for f in findings:
            f["evidence_verified"], f["match"] = verify(f, packed.files)
            f["fix_diff"] = safe_patch(f, packed.files)
            f["sources"] = excerpts(f, packed.files)
        result["dependency_edges"] = await asyncio.to_thread(
            merge_edges, packed.files, result["dependency_edges"]
        )
        if findings:
            t["verified_pct"] = round(
                100 * sum(f["evidence_verified"] for f in findings) / len(findings), 1
            )
        await emit("telemetry_update", telemetry=metrics(t))
        await emit(
            "stage_completed",
            stage="verify",
            message=f"{sum(f['evidence_verified'] for f in findings)}/{len(findings)} citations verified."
            if findings
            else "No citations to verify.",
        )
        if mock:
            await asyncio.sleep(delay)
        await emit(
            "stage_started",
            stage="snap",
            message=f"Calibrating {len(findings)} findings with Snap 1.3."
            if findings
            else "No findings. Skipping Snap.",
            counts={"calibrated": 0},
        )
        scored = 0

        async def snap_notify(message, wait_s=None):
            await emit("stage_progress", stage="snap", message=message, wait_s=wait_s)

        async def score(f):
            nonlocal scored
            state = await asyncio.to_thread(state_for, f, packed.files)
            if mock:
                await asyncio.sleep(delay)
                data = mock_score(f, state)
            else:
                data = await engine.score_with_snap(state=state, questions=QUESTIONS, notify=snap_notify)
            calibrate(f, data)
            t["snap_tokens"] += data["usage"]["input_tokens"]
            scored += 1
            await emit(
                "finding_calibrated",
                id=f["id"],
                risk=f["composite_risk_score"],
                message=f"Scored {scored}/{len(findings)} findings.",
                counts={"calibrated": scored},
            )

        async with asyncio.TaskGroup() as group:
            for f in findings:
                group.create_task(score(f))
        findings.sort(key=lambda f: -f["composite_risk_score"])
        await emit(
            "stage_completed",
            stage="snap",
            message="Scoring complete. Saving the report." if findings else "Saving the report.",
        )
        await emit("telemetry_update", telemetry=metrics(t))
        return dict(
            **result,
            run_id=run_id,
            manifest=manifest,
            status="completed",
            mode="mock" if mock else "live",
            created_at=datetime.now(timezone.utc).isoformat(),
            telemetry={
                **metrics(t),
                "passes": usage,
                "total_input_tokens": t["input_tokens"] + t["snap_tokens"],
                "models": [] if mock else [cfg.SAVANT] + ([cfg.SNAP] if scored else []),
                "candidate_count": sum(len(r["findings"]) for r in results),
            },
            pass4_response_id=judge["response_id"],
            history_tokens=sum(judge["usage"][k] for k in ("input_tokens", "output_tokens")),
        )
    finally:
        if engine:
            await engine.close()
