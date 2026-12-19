import json

import httpx
import pytest
from openai import AsyncOpenAI

from app.config import BASE
from app.schemas import PASS_SCHEMA
from app.snap_calibrator import QUESTIONS, calibrate, validate_distributions
from app.subq_client import SubQEngine, retry


def test_snap_distributions():
    distribution = {str(i): 0.25 for i in range(4)}
    data = dict(
        impact_score=distribution,
        remediation_effort=distribution,
        fix_urgency=dict.fromkeys(QUESTIONS["fix_urgency"]["criteria"], 0.25),
    )
    validate_distributions(data)
    for bad in (None, {}, {"0": 1}, {**distribution, "2": float("nan")}, {**distribution, "1": 0.9}):
        with pytest.raises(ValueError):
            validate_distributions({**data, "impact_score": bad})


@pytest.mark.parametrize(
    "status,attempts", [(429, 6), (529, 6), (503, 6), (507, 6), (401, 1), (402, 1), (400, 1), (422, 1)]
)
async def test_retry(monkeypatch, status, attempts):
    calls = []

    async def fail():
        calls.append(status)
        httpx.Response(status, request=httpx.Request("POST", BASE)).raise_for_status()

    async def backoff(d):
        assert 0.9 <= d <= 30.9

    monkeypatch.setattr("asyncio.sleep", backoff)
    with pytest.raises(httpx.HTTPStatusError):
        await retry(fail)
    assert len(calls) == attempts


async def test_sdk_stream(monkeypatch):
    # Exercise the real SDK against an in-process Responses SSE transcript.
    payload = {"specialist": "security", "summary": "ok", "findings": []}
    events = []

    async def progress(event, n):
        events.append(event)

    def handler(req):
        assert str(req.url) == BASE + "/responses"
        body = json.loads(req.content)
        assert body["model"] == "subq-savant-1.4" and body["stream"]
        assert body["instructions"] == "Review" and body["prompt_cache_key"] == "repoxray:t"
        assert "temperature" not in body and "conversation" not in body
        assert body["reasoning"] == {"effort": "high"}
        assert body["previous_response_id"] == "prev"
        assert body["text"]["format"]["strict"] and body["text"]["format"]["schema"] == PASS_SCHEMA
        answer = json.dumps(payload)
        items = [
            dict(type="reasoning", id="r", summary=[]),
            dict(
                type="message",
                id="m",
                status="completed",
                role="assistant",
                content=[dict(type="output_text", text=answer, annotations=[])],
            ),
        ]
        response = dict(
            id="next",
            status="completed",
            output=items,
            usage=dict(
                input_tokens=1000,
                input_tokens_details=dict(cached_tokens=500),
                output_tokens=55,
                output_tokens_details=dict(reasoning_tokens=13),
            ),
        )
        transcript = [
            dict(type="response.output_item.done", item=items[0]),
            dict(type="response.output_text.delta", delta=answer),
            dict(type="response.completed", response=response),
        ]
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            text="".join("data: " + json.dumps(event) + "\n\n" for event in transcript),
        )

    engine = SubQEngine("test")
    await engine.client.close()
    engine.client = AsyncOpenAI(
        api_key="test",
        base_url=BASE,
        max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    try:
        result = await engine.analyze_long_context(
            instructions="Review",
            user_input="# REPOSITORY SNAPSHOT",
            cache_key="repoxray:t",
            json_schema=PASS_SCHEMA,
            previous_response_id="prev",
            progress=progress,
        )
        assert result["parsed"] == payload and result["response_id"] == "next"
        assert result["usage"]["cached_tokens"] == 500 and result["usage"]["reasoning_tokens"] == 13
        assert events == ["response.output_item.done", "response.output_text.delta"]
    finally:
        await engine.close()


async def test_snap():
    def handler(req):
        assert str(req.url) == BASE + "/systemone"
        assert json.loads(req.content)["model"] == "subq-snap-1.3"
        return httpx.Response(
            200,
            json=dict(
                answers=dict(
                    is_real_bug=dict(noul=0.95),
                    false_positive_risk=dict(noul=0.04),
                    impact_score=dict(score=2.25, confidence=0.85),
                    remediation_effort=dict(score=1.4),
                    fix_urgency=dict(choice="this_sprint"),
                )
            ),
        )

    engine = SubQEngine("test")
    await engine.http.aclose()
    engine.http = httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(handler))
    try:
        result = await engine.score_with_snap(state={"file_path": "index.ts"}, questions=QUESTIONS)
        f = dict(evidence_verified=True, agreement_count=3)
        calibrate(f, result)
        assert not f["needs_human_review"]
        previous = f["composite_risk_score"]
        f["evidence_verified"] = False
        calibrate(f, result)
        assert f["needs_human_review"] and f["composite_risk_score"] < previous
        f["evidence_verified"] = True
        result["answers"]["is_real_bug"]["noul"] = 0.5
        calibrate(f, result)
        assert f["needs_human_review"]
    finally:
        await engine.close()
