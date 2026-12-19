import asyncio
import hashlib
import json
import re
import secrets
import socket
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timezone
from typing import Literal
from weakref import WeakValueDictionary

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from openai import APIConnectionError, APITimeoutError
from pydantic import BaseModel, Field, ValidationError
from sse_starlette import EventSourceResponse

from . import config as cfg
from .exporters import export, public, summary
from .mock_provider import offline_answer
from .orchestrator import ReviewLimit, audit
from .progress import Progress
from .prompts import INVESTIGATOR
from .repo_packer import InputError, from_github, from_zip, github
from .semgrep_compiler import InvalidRule, bundle, compile_rule
from .storage import Store
from .subq_client import ProviderError, SubQEngine

store = Store(cfg.DATA)
jobs = {}
tasks = set()
rule_locks = WeakValueDictionary()


@asynccontextmanager
async def lifespan(app):
    await store.init()
    yield
    for task in list(tasks):
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await store.db.close()


app = FastAPI(title="RepoXray", lifespan=lifespan)


class Limit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        origin = headers.get(b"origin", b"").decode("latin1")
        if origin and origin not in cfg.ORIGINS:
            return await JSONResponse({"detail": "Origin not allowed"}, 403)(scope, receive, send)
        limit = cfg.ZIP_LIMIT + 65536 if scope["path"].endswith("/start") else 65536
        size = 0

        async def guarded():
            nonlocal size
            event = await receive()
            size += len(event.get("body", b""))
            if size > limit:
                raise HTTPException(413, "Request too large.")
            return event

        if int(headers.get(b"content-length", b"0")) > limit:
            return await JSONResponse({"detail": "Request too large."}, 413)(scope, receive, send)
        await self.app(scope, guarded, send)


app.add_middleware(Limit)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-SubQ-API-Key", "Last-Event-ID"],
)


def owner(req, res=None):
    token = req.cookies.get("rx_session", "")
    if not re.fullmatch("[0-9a-f]{64}", token):
        token = secrets.token_hex(32)
        if res is not None:
            res.set_cookie(
                "rx_session",
                token,
                max_age=31536000,
                httponly=True,
                secure=req.url.scheme == "https",
                samesite="lax",
            )
    return hashlib.sha256(token.encode()).hexdigest()


def error_message(exc):
    if isinstance(exc, BaseExceptionGroup):
        return error_message(exc.exceptions[0])
    if isinstance(exc, (InputError, ProviderError)):
        return str(exc)
    code = getattr(getattr(exc, "response", None), "status_code", None)
    if code:
        return f"SubQ {code}: " + {
            401: "Check the API key.",
            402: "Insufficient credits.",
            403: "Model access denied.",
            404: "Model or response history unavailable.",
            429: "Rate limit reached. Retry later.",
            529: "Model overloaded. Retry later.",
            413: "Context too large.",
        }.get(code, "Request failed. Check the model and context size.")
    if isinstance(exc, (TimeoutError, httpx.TimeoutException, APITimeoutError)):
        return "Provider timed out while waiting for output. Retry or reduce the snapshot size."
    if isinstance(exc, (APIConnectionError, httpx.TransportError)):
        return "Lost the SubQ connection. Check network access and retry."
    if isinstance(exc, socket.gaierror):
        return "Cannot resolve github.com. Check DNS or upload a ZIP."
    if isinstance(exc, (ValidationError, json.JSONDecodeError)):
        return "SubQ returned an invalid structured response. Retry the audit."
    return "Review failed. Check repository access, connectivity and model output."


def get_key(req):
    key = req.headers.get("X-SubQ-API-Key", "").strip() or cfg.KEY
    if not key or not key.isascii() or not key.isprintable() or len(key) > 1024:
        raise HTTPException(401, "A valid SubQ key is required for a live review.")
    return key


async def lookup(req, rid):
    run = await store.get(owner(req), rid)
    if not run:
        raise HTTPException(404, "Audit unavailable in this browser.")
    if run["status"] == "running" and rid not in jobs:
        # A commit can race the initial SELECT. Read once more before treating
        # a missing worker as an interrupted write.
        run = await store.get(owner(req), rid)
        if run["status"] == "running":
            run.update(status="error", error="Could not save the audit. Check available disk space.")
    return run


@app.get("/api/health")
async def health():
    return dict(mode=cfg.MODE, key_configured=bool(cfg.KEY))


@app.get("/api/showcase")
async def showcase():
    return [summary(r) for r in store.snapshots.values()]


@app.get("/api/runs")
async def history(request: Request):
    rows = await store.list(owner(request))
    for row in rows:
        if row["status"] == "running":
            if job := jobs.get(row["run_id"]):
                counts = job.progress.counts
                row.update(
                    files=counts.get("included", 0),
                    tokens=counts.get("tokens", 0),
                    stages_done=sum(s["status"] == "done" for s in job.progress.stages.values()),
                )
            else:
                row.update(summary(await lookup(request, row["run_id"])))
    return rows


@app.get("/api/runs/{run_id}")
async def detail(run_id: str, request: Request):
    run = public(await lookup(request, run_id))
    if run["status"] == "completed":
        run["semgrep_rules"] = await store.rules(run)
    if job := jobs.get(run_id):
        run["progress"] = job.progress.snapshot()
    return run


@app.get("/api/audits/{run_id}/progress")
async def progress(run_id: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    run = await lookup(request, run_id)
    if job := jobs.get(run_id):
        return job.progress.snapshot()
    return run.get("progress") or {"status": run["status"], "error": run.get("error")}


@app.post("/api/audits/{run_id}/cancel")
async def cancel(run_id: str, request: Request):
    run = await lookup(request, run_id)
    job = jobs.get(run_id)
    if not job or job.finishing:
        return {"status": run["status"]}
    if not job.stopped.is_set():
        job.stopped.set()
        if job.started:
            job.task.cancel()
    return {"status": "cancelling"}


class Job:
    def __init__(self, rid):
        self.events = deque(maxlen=1024)
        self.signal = asyncio.Event()
        self.seq = 0
        self.progress = Progress(rid, cfg.MOCK)
        self.stopped = threading.Event()
        self.started = False
        self.finishing = False
        self.loop = asyncio.get_running_loop()

    def report(self, message, lifecycle=None, **counts):
        """Bridge the blocking Git/tokenization worker into the event loop."""
        if self.stopped.is_set():
            raise InputError("Packing cancelled.")
        self.loop.call_soon_threadsafe(
            self.publish,
            "stage_progress",
            dict(stage="pack", message=message, lifecycle=lifecycle, counts=counts),
        )

    def publish(self, event, body):
        if self.finishing and event not in ("audit_completed", "audit_error"):
            return
        if event not in ("audit_completed", "audit_error"):
            self.progress.record(event, body)
        self.seq += 1
        self.events.append(
            dict(event=event, data=json.dumps({**body, "seq": self.seq}), id=str(self.seq))
        )
        self.signal.set()

    async def emit(self, event, **body):
        self.publish(event, body)

    async def execute(self, uid, run, loader, key):
        rid = run["run_id"]
        self.started = True
        message = None
        candidates = []
        try:
            if self.stopped.is_set():
                raise asyncio.CancelledError
            result = await audit(rid, loader, key, self.emit, mock=cfg.MOCK)
            result["byok"] = run["byok"]
            result["started_at"] = run["created_at"]
            payload = json.dumps(result, ensure_ascii=False)
            if any(secret and secret in payload for secret in (key, cfg.KEY)):
                raise ProviderError("Credential detected in output; result discarded.")
        except asyncio.CancelledError:
            message = (
                "Audit cancelled." if self.stopped.is_set() else "Server shut down during the audit."
            )
        except Exception as exc:
            while isinstance(exc, BaseExceptionGroup):
                exc = exc.exceptions[0]
            if isinstance(exc, ReviewLimit):
                # Keep a small, explicitly unjudged list. Never store incomplete
                # provider output, source blocks, reasoning, or response IDs here.
                for stage, review in exc.completed.items():
                    for item in review["findings"]:
                        candidate = {
                            "stage": stage,
                            **{
                                k: item[k]
                                for k in ("title", "file_path", "start_line", "end_line", "description")
                            },
                        }
                        payload = json.dumps(candidate, ensure_ascii=False)
                        if not any(secret and secret in payload for secret in (key, cfg.KEY)):
                            candidates.append(candidate)
            message = error_message(exc)
        self.finishing = True
        self.stopped.set()
        event = "audit_error" if message else "audit_completed"
        if message:
            result = {**run, "status": "error", "error": message}
            if candidates:
                result["unjudged_candidates"] = candidates
        body = dict(run_id=rid, message=message or "Audit complete.")
        # Keep the observable worker running until the report is readable.
        final = deepcopy(self.progress)
        final.record(event, body)
        result["progress"] = final.snapshot()
        try:
            await store.save(uid, result)
            self.progress = final
            self.publish(event, body)
        except Exception:
            message = "Could not save the audit. Check available disk space."
            self.progress.record("audit_error", dict(message=message))
            try:
                await store.save(
                    uid,
                    {**run, "status": "error", "error": message, "progress": self.progress.snapshot()},
                )
            finally:
                self.publish("audit_error", dict(message=message))
        finally:
            jobs.pop(rid, None)

    async def stream(self, last):
        if (
            self.events
            and self.events[-1]["event"] in ("audit_error", "audit_completed")
            and last == self.seq
        ):
            yield self.events[-1]
            return
        if last > self.seq:
            last = 0
        while True:
            self.signal.clear()
            for event in list(self.events):
                if int(event["id"]) > last:
                    last = int(event["id"])
                    yield event
                    if event["event"] in ("audit_error", "audit_completed"):
                        return
            # Report current state on connect, whenever the stage changes, and
            # during long silences when the provider only emits keep-alives.
            yield {"event": "progress_snapshot", "data": json.dumps(self.progress.snapshot())}
            if last >= self.seq:
                try:
                    await asyncio.wait_for(self.signal.wait(), timeout=3)
                except TimeoutError:
                    continue


@app.post("/api/audits/start", status_code=202)
async def start(request: Request, response: Response):
    key = None if cfg.MOCK else get_key(request)
    if len(jobs) >= 4:
        raise HTTPException(429, "Audit queue full. Retry when a run finishes.")
    raw = None
    if "application/json" in request.headers.get("content-type", ""):
        try:
            form = await request.json()
            if not isinstance(form, dict):
                raise ValueError()
        except ValueError:
            raise HTTPException(400, "Expected a repository object.") from None
    else:
        async with request.form(max_files=1, max_fields=4, max_part_size=8192) as form:
            upload = form.get("file") or form.get("zip")
            if upload is not None:
                name = getattr(upload, "filename", "") or ""
                if not name.lower().endswith(".zip"):
                    raise HTTPException(422, "Choose a ZIP file.")
                raw = await upload.read(cfg.ZIP_LIMIT + 1)
                if len(raw) > cfg.ZIP_LIMIT:
                    raise HTTPException(413, "ZIP exceeds 50 MB.")
    url = str(form.get("url") or form.get("github_url") or "").strip()
    branch = str(form.get("branch") or "").strip()
    if bool(url) == (raw is not None):
        raise HTTPException(422, "Choose one GitHub URL or ZIP.")
    try:
        repo = github(url, branch) if url else name[:128]
    except InputError as exc:
        raise HTTPException(422, str(exc)) from None

    def load():
        return (
            from_github(url, branch, report=job.report)
            if url
            else from_zip(raw, name, report=job.report)
        )

    rid = secrets.token_hex(16)
    uid = owner(request, response)
    run = dict(
        run_id=rid,
        status="running",
        mode=cfg.MODE if cfg.MOCK else "live",
        repo=repo,
        created_at=datetime.now(timezone.utc).isoformat(),
        byok=bool(request.headers.get("X-SubQ-API-Key", "").strip()),
    )
    if any(
        secret and secret in json.dumps(run)
        for secret in (key, cfg.KEY, request.headers.get("X-SubQ-API-Key"))
    ):
        raise HTTPException(400, "Remove credentials from source metadata.")
    if len(jobs) >= 4:
        raise HTTPException(429, "Audit queue full. Try later.")
    job = jobs[rid] = Job(rid)
    try:
        await store.save(uid, run)
    except BaseException:
        jobs.pop(rid, None)
        raise
    task = job.task = asyncio.create_task(job.execute(uid, run, load, key))
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return {"run_id": rid}


@app.get("/api/audits/{run_id}/stream")
async def stream(run_id: str, request: Request):
    run = await lookup(request, run_id)
    job = jobs.get(run_id)
    last = request.headers.get("last-event-id", "0")

    async def terminal():
        current = await lookup(request, run_id)
        if current["status"] == "completed":
            yield dict(event="audit_completed", data=json.dumps(dict(run_id=run["run_id"])))
        else:
            yield dict(
                event="audit_error",
                data=json.dumps(dict(message=current.get("error", "Run interrupted."))),
            )

    return EventSourceResponse(
        job.stream(int(last) if last.isascii() and last.isdigit() and len(last) < 16 else 0)
        if job
        else terminal(),
        ping=10,
        headers={
            "Cache-Control": "private, no-store, no-transform",
            "X-Accel-Buffering": "no",
            "Content-Encoding": "identity",
        },
    )


@app.post("/api/runs/{run_id}/findings/{finding_id}/semgrep")
async def semgrep(run_id: str, finding_id: str, request: Request):
    run = await lookup(request, run_id)
    f = next((f for f in run.get("findings", []) if f["id"] == finding_id), None)
    if not f:
        raise HTTPException(404, "Finding not found.")
    if not f["evidence_verified"]:
        raise HTTPException(409, "Only verified findings can be compiled.")
    async with rule_locks.setdefault((run_id, finding_id), asyncio.Lock()):
        if cached := (await store.rules(run)).get(finding_id):
            return cached
        if run_id in store.snapshots or run["mode"] != "live":
            raise HTTPException(
                409, "No precompiled rule for this finding. Choose a finding marked CI rule."
            )
        if run.get("byok") and not request.headers.get("X-SubQ-API-Key", "").strip():
            raise HTTPException(401, "Enter the original SubQ key to compile.")
        key = get_key(request)
        try:
            rule = await compile_rule(run, f, key)
        except InvalidRule as exc:
            raise HTTPException(422, str(exc)) from None
        except Exception as exc:
            raise HTTPException(502, error_message(exc)) from None
        if any(s and s in json.dumps(rule, ensure_ascii=False) for s in (key, cfg.KEY)):
            raise HTTPException(422, "Credential detected. Rule discarded.")
        await store.add_rule(run_id, finding_id, rule)
        return rule


@app.get("/api/runs/{run_id}/export/{format}")
async def download(
    run_id: str, format: Literal["sarif", "json", "patch", "markdown", "semgrep"], request: Request
):
    run = await lookup(request, run_id)
    if run["status"] != "completed":
        raise HTTPException(409, "Run not complete.")
    if format == "semgrep":
        try:
            text = bundle(await store.rules(run))
        except InvalidRule as exc:
            raise HTTPException(409, str(exc)) from None
        return Response(
            text,
            media_type="application/yaml",
            headers={"Content-Disposition": 'attachment; filename="repoxray-rules.yml"'},
        )
    if format == "json":
        run = {**run, "semgrep_rules": await store.rules(run)}
    body, mime, ext = export(run, format)
    return Response(
        body,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="repoxray-{run_id}.{ext}"'},
    )


class Question(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    preset: str | None = Field(None, max_length=100)
    parent_response_id: str | None = Field(None, max_length=256)
    scope: Literal["full", "finding"] | None = None


def finding_context(f):
    """Bound the focused prompt, prioritizing the citation over surrounding lines."""
    fields = (
        "id",
        "title",
        "file_path",
        "start_line",
        "end_line",
        "description",
        "verbatim_excerpt",
        "fix_guidance",
        "evidence_verified",
        "fix_diff",
    )
    evidence = {k: f[k][:4000] if isinstance(f[k], str) else f[k] for k in fields if k in f}
    sources = {}
    for path, source in list(f.get("sources", {}).items())[:4]:
        sources[path] = {"start": source["start"], "code": source["code"][:8000]}
    return {**evidence, "sources": sources}


async def investigation_events(answer, secrets_to_hide):
    """Stream only assistant text. Withhold the tail so a key split across deltas cannot leak."""
    queue = asyncio.Queue(maxsize=64)
    tail = ""
    hold = max((len(secret) - 1 for secret in secrets_to_hide), default=0)
    last_flush = 0

    async def notify(message, wait_s=None):
        await queue.put(dict(type="status", message=message))

    async def text(delta):
        nonlocal tail, last_flush
        tail += delta
        if any(key in tail for key in secrets_to_hide):
            raise ProviderError("Credential detected in response; answer discarded.")
        now = time.monotonic()
        if len(tail) > hold and now - last_flush >= 0.12:
            n = len(tail) - hold
            await queue.put(dict(type="text", text=tail[:n]))
            tail = tail[n:]
            last_flush = now

    async def work():
        try:
            turn = await answer(notify, text)
            await queue.put(dict(type="complete", turn=turn))
        except Exception as exc:
            await queue.put(dict(type="error", message=error_message(exc)))

    task = asyncio.create_task(work())
    try:
        yield {"data": json.dumps({"type": "status", "message": "Preparing evidence…"})}
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=4)
            except TimeoutError:
                item = dict(type="heartbeat")
            yield {"data": json.dumps(item)}
            if item["type"] in ("complete", "error"):
                return
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@app.get("/api/runs/{run_id}/findings/{finding_id}/investigate")
async def turns(run_id: str, finding_id: str, request: Request):
    await lookup(request, run_id)
    return await store.turns(owner(request), run_id, finding_id)


@app.post("/api/runs/{run_id}/findings/{finding_id}/investigate")
async def investigate(run_id: str, finding_id: str, q: Question, request: Request, response: Response):
    run = await lookup(request, run_id)
    f = next((x for x in run.get("findings", []) if x["id"] == finding_id), None)
    if not f:
        raise HTTPException(404, "Finding not found.")
    uid = owner(request, response)
    scope = q.scope or "full"
    parent = run.get("pass4_response_id")
    history = run.get("history_tokens", 0)
    if q.parent_response_id:
        prior = await store.turns(uid, run_id, finding_id)
        match = next((t for t in prior if t["response_id"] == q.parent_response_id), None)
        if not match:
            raise HTTPException(409, "Unknown branch for this finding.")
        scope = match.get("scope", "full")
        if q.scope and q.scope != scope:
            raise HTTPException(409, "Start a new branch to change the evidence scope.")
        parent = q.parent_response_id
        history = match["usage"].get("input_tokens", 0) + match["usage"].get("output_tokens", 0)
    elif scope == "finding":
        parent = None
        history = 0
    offline = run_id in store.snapshots or run["mode"] == "mock"
    key = None
    if not offline:
        if run.get("byok") and not request.headers.get("X-SubQ-API-Key", "").strip():
            raise HTTPException(401, "Enter the original SubQ key to continue.")
        key = get_key(request)
    protected = {s for s in (key, cfg.KEY, request.headers.get("X-SubQ-API-Key", "").strip()) if s}
    payload = {"active_finding": finding_id, "question": q.prompt, "preset": q.preset}
    focused = scope == "finding"
    if focused and not parent:
        payload["evidence"] = finding_context(f)
    user_input = json.dumps(payload, ensure_ascii=False)
    if any(s in user_input or s in q.prompt for s in protected):
        raise HTTPException(400, "Remove credentials from the conversation.")

    async def answer(notify=None, on_text=None):
        start = time.monotonic()
        if offline:
            reply = offline_answer(f, q.preset or q.prompt)
            rid, usage = secrets.token_hex(16), {}
        else:
            client = await asyncio.to_thread(SubQEngine, key)
            try:
                instructions = INVESTIGATOR
                if focused:
                    instructions += " You have only a finding and saved excerpts. State when context is missing. Answer directly."
                result = await client.analyze_long_context(
                    instructions=instructions,
                    user_input=user_input,
                    cache_key="repoxray:" + run_id + (":finding:" + finding_id if focused else ""),
                    previous_response_id=parent,
                    history_tokens=history,
                    reasoning_effort="low" if focused else "high",
                    notify=notify,
                    on_text=on_text,
                )
                reply, rid, usage = result["text"], result["response_id"], result["usage"]
            finally:
                await client.close()
        data = dict(
            response_id=rid,
            parent_response_id=q.parent_response_id,
            prompt=q.prompt,
            answer_markdown=reply,
            usage=usage,
            scope=scope,
            elapsed=round(time.monotonic() - start, 2),
        )
        if any(s in json.dumps(data, ensure_ascii=False) or s in reply for s in protected):
            raise ProviderError("Credential detected in response; answer discarded.")
        await store.add_turn(uid, run_id, finding_id, data)
        return data

    if not offline and "text/event-stream" in request.headers.get("accept", ""):
        return EventSourceResponse(
            investigation_events(answer, protected),
            headers={
                "Cache-Control": "private, no-store, no-transform",
                "Content-Encoding": "identity",
                "X-Accel-Buffering": "no",
            },
        )
    try:
        return await answer()
    except Exception as exc:
        raise HTTPException(502, error_message(exc)) from None
