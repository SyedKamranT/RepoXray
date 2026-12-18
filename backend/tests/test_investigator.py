import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def investigator(tmp_path, monkeypatch):
    monkeypatch.delenv("REPOXRAY_DB", raising=False)
    monkeypatch.setattr(main, "store", main.Store(tmp_path))
    monkeypatch.setattr(main.cfg, "KEY", "test-secret")
    calls = []

    class Local:
        def __init__(self, key):
            assert key == "test-secret"

        async def analyze_long_context(self, **kwargs):
            calls.append(kwargs)
            if kwargs["notify"]:
                await kwargs["notify"]("Savant is reasoning.")
                await kwargs["on_text"]("This is a streamed answer.")
                if "split" in kwargs["user_input"]:
                    await kwargs["on_text"]("test-")
                    await kwargs["on_text"]("secret")
            return dict(
                text="This is a streamed answer.",
                response_id=f"response-{len(calls)}",
                usage={"input_tokens": 1500, "output_tokens": 100},
            )

        async def close(self):
            pass

    monkeypatch.setattr(main, "SubQEngine", Local)
    run = dict(
        run_id="example",
        mode="live",
        status="completed",
        pass4_response_id="judge",
        history_tokens=3434888,
        findings=[
            dict(id="f1", title="Example", sources={"main.py": {"start": 1, "code": "x" * 20000}}),
            dict(id="f2", title="Other"),
        ],
    )

    async def lookup(request, run_id):
        return run

    monkeypatch.setattr(main, "lookup", lookup)
    with TestClient(main.app) as c:
        c.cookies.set("rx_session", "a" * 64)
        yield c, calls


path = "/api/runs/example/findings/f1/investigate"
headers = {"Accept": "text/event-stream"}


def test_focused_stream_and_branch_isolation(investigator):
    c, calls = investigator
    res = c.post(path, headers=headers, json={"prompt": "Why?", "scope": "finding"})
    assert res.headers["content-encoding"] == "identity"
    events = [json.loads(line[5:]) for line in res.text.splitlines() if line.startswith("data:")]
    assert [event["type"] for event in events] == ["status", "status", "text", "complete"]
    assert events[-1]["turn"]["scope"] == "finding"
    assert len(calls[0]["user_input"]) < 9000 and "main.py" in calls[0]["user_input"]
    assert calls[0]["previous_response_id"] is None and calls[0]["history_tokens"] == 0
    assert calls[0]["reasoning_effort"] == "low"
    assert len(c.get(path).json()) == 1
    q = {"prompt": "More", "parent_response_id": "response-1"}
    assert c.post(path, json=q).status_code == 200
    assert calls[1]["previous_response_id"] == "response-1" and calls[1]["history_tokens"] == 1600
    assert c.post(path, json={**q, "scope": "full"}).status_code == 409
    assert c.post(path.replace("f1", "f2"), json=q).status_code == 409
    assert c.post(path, json={"prompt": "Full"}).status_code == 200
    assert calls[-1]["previous_response_id"] == "judge" and calls[-1]["history_tokens"] == 3434888
    assert calls[-1]["reasoning_effort"] == "high"


def test_no_secret_or_unfinished_turn(investigator):
    c, calls = investigator
    assert c.post(path, json={"prompt": "test-secret"}).status_code == 400
    assert not calls
    res = c.post(path, headers=headers, json={"prompt": "split"})
    assert "discarded" in res.text and "test-secret" not in res.text
    assert c.get(path).json() == []


async def test_disconnect_cancels_upstream():
    closed = asyncio.Event()

    async def answer(notify, text):
        try:
            await notify("Connected")
            await asyncio.Event().wait()
        finally:
            closed.set()

    stream = main.investigation_events(answer, set())
    await anext(stream)
    await anext(stream)
    await stream.aclose()
    assert closed.is_set()
