"""Exercise real HTTP and SDK contracts. Never print prompts, headers or provider bodies."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config as cfg
from app import main
from app.evidence_verifier import verify
from app.orchestrator import audit
from app.repo_packer import from_github
from app.schemas import SPECIALISTS
from app.snap_calibrator import QUESTIONS

CHECKS = [
    "HTTP 200 + strict Pydantic passes 1-4",
    "Completed without truncation",
    "Cache hits on passes 2, 3, 4",
    "Snap HTTP 200 + five decisions",
    "Evidence independently checked",
    "Two grounded investigator branches",
]


async def smoke(repo, checks, root):
    if not cfg.KEY or cfg.MOCK:
        raise ValueError("Live mode required")
    packed = from_github(repo)
    print(packed.manifest["repo"], packed.manifest["commit"], packed.manifest["tokens"], flush=True)
    if not 15000 <= packed.manifest["tokens"] <= 60000:
        raise ValueError("Smoke repository outside 15K–60K")
    rid = "smoke-" + secrets.token_hex(12)
    statuses, snap, parents, systems = [], [], [], set()
    original = httpx.AsyncClient.send

    async def inspect(client, request, **kwargs):
        if request.url.host != "api.subq.ai":
            return await original(client, request, **kwargs)
        body = json.loads(request.content)
        res = await original(client, request, **kwargs)
        if request.url.path == "/v1/responses":
            if body.get("previous_response_id"):
                parents.append(body["previous_response_id"])
            else:
                statuses.append(res.status_code)
                systems.add(body["instructions"])
                if (
                    not body["input"].startswith(packed.prefix + "\n\nEND SNAPSHOT\n")
                    or body["prompt_cache_key"] != "repoxray:" + rid
                    or not body["text"]["format"]["strict"]
                ):
                    raise RuntimeError("Prefix changed")
            if (
                body["model"] != cfg.SAVANT
                or not body["instructions"]
                or "temperature" in body
                or "conversation" in body
            ):
                raise RuntimeError("Unexpected request")
        elif request.url.path == "/v1/systemone":
            if res.status_code == 200:
                answers = res.json()["answers"]
                snap.append(
                    body["model"] == cfg.SNAP
                    and set(QUESTIONS) <= set(answers)
                    and all(
                        answers[q].get("probabilities")
                        for q in ("impact_score", "remediation_effort", "fix_urgency")
                    )
                )
        return res

    async def emit(event, **data):
        if event in ("stage_started", "pass_completed"):
            print(data["stage"], data["message"], flush=True)

    with patch.object(httpx.AsyncClient, "send", inspect):
        run = await audit(rid, lambda: packed, cfg.KEY, emit)
        passes = run["telemetry"]["passes"]
        usage = {p["stage"]: p["cached_tokens"] for p in passes}
        checks[0] = statuses.count(200) == 4 and 400 not in statuses and len(usage) == 4
        # The SDK adapter raises unless response.status == completed.
        checks[1] = len(passes) == 4 and not any("truncated" in s for s in usage)
        checks[2] = len(systems) == 1 and all(usage[s] > 0 for s in (*SPECIALISTS[1:], "judge"))
        print(
            "Wire prefix + cache key checked; distinct instructions:",
            len(systems),
            "cached:",
            usage,
            flush=True,
        )
        findings = run["findings"]
        checks[3] = (
            bool(findings)
            and len(snap) == len(findings)
            and all(snap)
            and run["telemetry"]["snap_tokens"] > 0
        )
        valid = [f for f in findings if verify(f, packed.files)[0]]
        print(
            "Verified", len(valid), "/", len(findings), run["telemetry"]["verified_pct"], "%", flush=True
        )
        checks[4] = bool(valid) and all(
            verify(f, packed.files)[0] == f["evidence_verified"] for f in findings
        )
        if not valid or cfg.KEY in json.dumps(run, ensure_ascii=False):
            return
        token = secrets.token_hex(32)
        with (
            patch.object(main, "store", main.Store(root)),
            patch.dict(os.environ, REPOXRAY_DB=":memory:"),
        ):
            async with (
                main.lifespan(main.app),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app),
                    base_url="http://local",
                    cookies={"rx_session": token},
                ) as c,
            ):
                await main.store.save(hashlib.sha256(token.encode()).hexdigest(), run)
                ids = set()
                for i, f in enumerate((valid * 2)[:2]):
                    q = ("Summarize the ordinary behavior", "Describe a regression test")[i]
                    ref = f"{f['file_path']}:{f['start_line']}"
                    res = await c.post(
                        f"/api/runs/{rid}/findings/{f['id']}/investigate",
                        json={
                            "prompt": f"{q} in one sentence. Include the exact source reference {ref}.",
                            "scope": "full",
                        },
                    )
                    print("Branch", i + 1, "HTTP", res.status_code, flush=True)
                    if res.status_code != 200:
                        return
                    t = res.json()
                    if (
                        not re.search(re.escape(ref) + r"(?!\d)", t["answer_markdown"])
                        or t["parent_response_id"] is not None
                    ):
                        return
                    ids.add(t["response_id"])
                checks[5] = (
                    len(ids) == 2
                    and parents == [run["pass4_response_id"]] * 2
                    and not ids.intersection(parents)
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default="https://github.com/pallets/itsdangerous")
    checks = [False] * 6
    try:
        with TemporaryDirectory() as root:
            asyncio.run(smoke(parser.parse_args().repo, checks, Path(root)))
    except Exception as exc:
        print(
            type(exc).__name__,
            main.error_message(exc)
            if not isinstance(exc, ValueError)
            else "Check mode, repository size and validation.",
        )
    for ok, label in zip(checks, CHECKS, strict=True):
        print("PASS" if ok else "FAIL", label)
    sys.exit(0 if all(checks) else 1)
