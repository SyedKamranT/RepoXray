import asyncio
import io
import json
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.progress import Progress
from app.subq_client import Budget, retry


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.delenv("REPOXRAY_DB", raising=False)
    monkeypatch.setattr(main.cfg, "MOCK", True)
    monkeypatch.setattr(main.cfg, "KEY", "")
    monkeypatch.setattr(main, "store", main.Store(tmp_path))
    with TestClient(main.app) as c:
        yield c


def test_timing():
    now = 0
    progress = Progress("test", clock=lambda: now)
    assert progress.snapshot()["eta"] is None
    progress.record("telemetry_update", {"telemetry": {"tokens": 74}})
    eta = progress.snapshot()["eta"]
    assert 0 < eta["low"] < 10 < eta["high"] < 60
    progress.record("stage_started", dict(stage="security", message="Starting"))
    now = 3
    progress.record("pass_completed", dict(stage="security", message="Done"))
    assert progress.snapshot()["eta"]["basis"] == "Observed pass times"
    progress.record("stage_started", dict(stage="logic_concurrency"))
    progress.record("stage_progress", dict(stage="logic_concurrency", message="Waiting", wait_s=60))
    assert progress.snapshot()["eta"]["high"] > 60
    now = 90
    assert progress.snapshot()["eta"]["overdue"]
    progress.record("audit_error", dict(message="Interrupted"))
    now += 100
    assert progress.snapshot()["elapsed"] == 90
    assert progress.snapshot()["eta"]["high"] == 0


def test_log_coalesces_deltas_and_keeps_latest_detail():
    now = 0
    p = Progress("test", clock=lambda: now)
    p.record("stage_started", dict(stage="security", message="Started"))
    for i in range(2000):
        now = i / 2
        p.record(
            "stage_progress",
            dict(stage="security", lifecycle="response.output_text.delta", message=str(i)),
        )
    snapshot = p.snapshot()
    assert len(snapshot["logs"]) == 160
    assert snapshot["logs"][-1]["message"] == "1990"
    assert snapshot["stages"]["security"]["detail"] == "1999"


async def test_subscribers_resume_and_receive_heartbeat_during_silence():
    job = main.Job("test")
    await job.emit("stage_started", stage="pack", message="Indexing")
    await job.emit("stage_progress", stage="pack", message="Checking")
    first = job.stream(1)
    second = job.stream(2)
    assert (await anext(first))["id"] == "2"
    for stream in (first, second):
        assert (await anext(stream))["event"] == "progress_snapshot"
    tick = await asyncio.wait_for(anext(first), 5)
    assert json.loads(tick["data"])["elapsed"] >= 2.9
    job.publish("audit_error", dict(message="Interrupted"))
    for stream in (first, second, job.stream(job.seq)):
        assert (await anext(stream))["event"] == "audit_error"
        with pytest.raises(StopAsyncIteration):
            await anext(stream)


def test_cancellation_and_queue_limits(client, monkeypatch):
    async def stalled(rid, loader, key, emit, **kwargs):
        await emit("stage_started", stage="pack", message="Cloning")
        await asyncio.Event().wait()

    monkeypatch.setattr(main, "audit", stalled)
    url = {"url": "https://github.com/octocat/Hello-World"}
    ids = [client.post("/api/audits/start", json=url).json()["run_id"] for _ in range(4)]
    assert client.post("/api/audits/start", json=url).status_code == 429
    for rid in ids:
        path = "/api/audits/" + rid
        assert client.get(path + "/progress").json()["status"] == "running"
        assert client.post(path + "/cancel").json()["status"] == "cancelling"
        assert "audit_error" in client.get(path + "/stream", headers={"Last-Event-ID": "bad"}).text
        run = client.get("/api/runs/" + rid).json()
        assert run["error"] == "Audit cancelled."
        assert run["progress"]["status"] == "error"
        assert client.post(path + "/cancel").json()["status"] == "error"
    assert not main.jobs


@pytest.mark.parametrize(
    "body,error", [(b"broken", "Invalid or unsupported ZIP"), (None, "No readable source")]
)
def test_pack_failure_replay(client, body, error):
    if body is None:
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as z:
            z.writestr(".env", "SENSITIVE")
        body = raw.getvalue()
    rid = client.post("/api/audits/start", files={"file": ("demo.zip", body)}).json()["run_id"]
    path = f"/api/audits/{rid}"
    assert error in client.get(path + "/stream").text
    progress = client.get(path + "/progress").json()
    assert progress["stages"]["pack"]["status"] == "error"
    assert "SENSITIVE" not in str(progress)
    assert error in client.get(path + "/stream").text


@pytest.mark.parametrize(
    "payload,code",
    [
        ([], 400),
        ({}, 422),
        ({"url": "http://github.com/octocat/Hello-World"}, 422),
        ({"url": "https://github.com/octocat/Hello-World", "branch": "bad..branch"}, 422),
    ],
)
def test_bad_starts_do_not_queue(client, payload, code):
    assert client.post("/api/audits/start", json=payload).status_code == code
    assert not main.jobs


def test_report_save_failure_is_terminal(client, monkeypatch):
    original = main.store.save

    async def save(uid, run):
        if run["status"] == "completed":
            raise OSError("test write failure")
        await original(uid, run)

    async def audit(rid, *args, **kwargs):
        return dict(run_id=rid, status="completed")

    monkeypatch.setattr(main.store, "save", save)
    monkeypatch.setattr(main, "audit", audit)
    rid = client.post("/api/audits/start", files={"file": ("demo.zip", b"test")}).json()["run_id"]
    path = f"/api/audits/{rid}"
    assert "audit_error" in client.get(path + "/stream").text
    state = client.get(path + "/progress").json()
    assert state["status"] == "error"
    assert "disk space" in state["logs"][-1]["message"]


def test_provider_timeout_is_sanitized(client, monkeypatch):
    async def audit(rid, loader, key, emit, **kwargs):
        await emit("stage_started", stage="judge", message="Reviewing")
        raise httpx.ReadTimeout("sensitive test data")

    monkeypatch.setattr(main, "audit", audit)
    rid = client.post("/api/audits/start", files={"file": ("demo.zip", b"test")}).json()["run_id"]
    path = f"/api/audits/{rid}"
    assert "timed out" in client.get(path + "/stream").text
    state = client.get(path + "/progress").json()
    assert state["stages"]["judge"]["status"] == "error"
    assert "sensitive" not in str(state)


async def test_retry_messages_and_quota_wait(monkeypatch):
    messages = []

    async def notify(msg, delay):
        messages.append((msg, delay))

    async def attempt():
        if not messages:
            httpx.Response(429, request=httpx.Request("POST", "https://example.org")).raise_for_status()
        return True

    async def backoff(seconds):
        assert seconds == messages[0][1]

    monkeypatch.setattr(asyncio, "sleep", backoff)
    assert await retry(attempt, notify)
    assert "429" in messages[0][0]
    budget = Budget(inputs=100)
    async with budget.reserve(80):
        pass
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.1), budget.reserve(80, notify=notify):
            pytest.fail("reservation should block")
    assert "quota" in messages[-1][0] and 59 < messages[-1][1] <= 60
    assert budget.active == 0
