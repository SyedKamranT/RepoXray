"""Replay truncated Savant SSE through the SDK and the real audit pipeline."""

import io
import json
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from app import main, orchestrator, subq_client
from app.config import BASE
from app.mock_provider import mock_review, mock_score
from app.repo_packer import from_zip
from app.schemas import SPECIALISTS


@pytest.fixture
def replay(monkeypatch, tmp_path):
    monkeypatch.delenv("REPOXRAY_DB", raising=False)
    monkeypatch.setattr(main, "store", main.Store(tmp_path))
    monkeypatch.setattr(main.cfg, "MOCK", False)
    monkeypatch.setattr(main.cfg, "KEY", "fixture-secret")
    monkeypatch.setattr(subq_client, "savant_budget", subq_client.Budget(inputs=50_000_000))
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr("app.py", "async def wait():\n    time.sleep(1)\n")
    packed = from_zip(raw.getvalue(), "demo.zip")
    parts = mock_review(packed)
    stages = (*SPECIALISTS, "judge")
    monkeypatch.setattr(main, "from_zip", lambda *args, **kwargs: packed)
    # Reproduce large-input scheduling without sending or retaining repository text.
    monkeypatch.setattr(
        subq_client, "count", lambda s: packed.manifest["tokens"] if s.startswith(packed.prefix) else 600
    )

    def run(target, failures, reason="max_output_tokens", tokens=3_499_664):
        calls = []
        packed.manifest["tokens"] = tokens

        def handler(request):
            body = json.loads(request.content)
            stage = (
                "judge"
                if body["text"]["format"]["name"] == "consensus_audit"
                else body["input"].split()[-1]
            )
            calls.append((stage, body))
            cut = stage == target and sum(s == stage for s, _ in calls) <= failures
            status = "incomplete" if cut else "completed"
            text = '{"truncated_marker":' if cut else json.dumps(parts[stages.index(stage)])
            response = dict(
                id=f"answer-{len(calls)}",
                status=status,
                incomplete_details={"reason": reason} if cut else None,
                usage=dict(
                    input_tokens=tokens,
                    output_tokens=body["max_output_tokens"] if cut else 100,
                    output_tokens_details=dict(reasoning_tokens=31000 if cut else 50),
                ),
                output=[
                    dict(type="message", role="assistant", content=[dict(type="output_text", text=text)])
                ],
            )
            event = {"type": f"response.{status}", "response": response}
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                text="data: " + json.dumps(event) + "\n\n",
            )

        class LocalEngine(subq_client.SubQEngine):
            def __init__(self, key):
                self.client = AsyncOpenAI(
                    api_key=key,
                    base_url=BASE,
                    max_retries=0,
                    http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
                )

            async def score_with_snap(self, *, state, **kwargs):
                return mock_score(parts[3]["findings"][0], state)

            async def close(self):
                await self.client.close()

        monkeypatch.setattr(orchestrator, "SubQEngine", LocalEngine)
        with TestClient(main.app) as c:
            rid = c.post("/api/audits/start", files={"file": ("demo.zip", raw.getvalue())}).json()[
                "run_id"
            ]
            events = c.get(f"/api/audits/{rid}/stream").text
            run = c.get("/api/runs/" + rid).json()
            assert "truncated_marker" not in events + str(run)
            assert "fixture-secret" not in events + str(run)
            assert "unjudged_candidates" not in events
            if run["status"] == "error":
                assert c.get(f"/api/runs/{rid}/export/json").status_code == 409
            return calls, run

    return run


@pytest.mark.parametrize("target", [*SPECIALISTS, "judge"])
def test_large_truncation_retries_only_one_stage(replay, target):
    calls, run = replay(target, 1)
    assert run["status"] == "completed"
    assert [k for k, _ in calls] == [
        k for k in (*SPECIALISTS, "judge") for _ in range(2 if k == target else 1)
    ]
    assert all(body["max_output_tokens"] == 65536 for _, body in calls)
    assert len({body["prompt_cache_key"] for _, body in calls}) == 1
    originals = [body for _, body in calls if body["reasoning"]["effort"] == "high"]
    assert len({body["instructions"] for body in originals}) == 1
    prefixes = {body["input"].split("\n\nEND SNAPSHOT\n")[0] for body in originals}
    assert len(prefixes) == 1 and prefixes.pop().startswith("# REPOSITORY SNAPSHOT\n")
    first, second = [body for k, body in calls if k == target]
    assert first["input"] == second["input"]
    assert first["reasoning"] == {"effort": "high"} and second["reasoning"] == {"effort": "low"}
    assert first["text"] == second["text"] and first["instructions"] != second["instructions"]
    assert "previous_response_id" not in second
    assert run["telemetry"]["output_tokens"] == 65536 + 400
    assert run["telemetry"]["reasoning_tokens"] == 31000 + 200
    assert run["telemetry"]["input_tokens"] == 5 * 3_499_664
    assert run["progress"]["stages"][target]["status"] == "done"
    assert any("Retrying this pass once" in item["message"] for item in run["progress"]["logs"])
    assert run["findings"][0]["evidence_verified"]


def test_small_parallel_review_doubles_truncated_budget(replay):
    calls, run = replay("logic_concurrency", 1, tokens=2000)
    assert run["status"] == "completed"
    assert [b["max_output_tokens"] for stage, b in calls if stage == "logic_concurrency"] == [
        32768,
        65536,
    ]
    assert len(calls) == 5


@pytest.mark.parametrize("target,completed", [("security", 0), ("logic_concurrency", 1), ("judge", 3)])
def test_double_truncation_never_becomes_consensus(replay, target, completed):
    calls, run = replay(target, 2)
    assert len(calls) == completed + 2
    assert run["status"] == "error" and "twice" in run["error"]
    assert "health_grade" not in run and "findings" not in run
    candidates = run.get("unjudged_candidates", [])
    assert {c["stage"] for c in candidates} == set(SPECIALISTS[:completed])
    assert all("verbatim_excerpt" not in c for c in candidates)
    assert run["progress"]["telemetry"]["output_tokens"] == 2 * 65536 + completed * 100


def test_content_filter_does_not_trigger_output_retry(replay):
    calls, run = replay("security", 1, reason="content_filter")
    assert run["status"] == "error" and len(calls) == 1
