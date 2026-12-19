"""Bounded, source-free audit progress shared by SSE, status reads and saved reports."""

import logging
import math
import statistics
import time
from collections import deque
from datetime import datetime, timezone

from .config import CACHE_MIN, IN_FLIGHT, WARM
from .schemas import SPECIALISTS

STAGES = ("pack", *SPECIALISTS, "judge", "verify", "snap")
log = logging.getLogger("uvicorn.error")


class Progress:
    def __init__(self, rid, mock=False, clock=time.monotonic):
        self.rid = rid
        self.mock = mock
        self.clock = clock
        self.start = clock()
        self.status = "running"
        self.timeline = deque(maxlen=160)
        self.stages = {}
        self.telemetry = None
        self.counts = {}
        self.last_log = {}
        self.updated = 0
        self.version = 0
        self.end = None

    def record(self, event, data):
        now = self.clock()
        elapsed = round(now - self.start, 2)
        stage = data.get("stage")
        detail = data.get("message")
        self.version += 1
        if event == "telemetry_update":
            self.telemetry = data["telemetry"]
            return
        if event == "stage_started":
            self.stages[stage] = {"start": elapsed, "status": "running"}
        if event in ("pass_completed", "stage_completed"):
            self.stages[stage].update(status="done", end=elapsed)
        if event in ("audit_error", "audit_completed"):
            self.status = "completed" if event == "audit_completed" else "error"
            self.end = elapsed
            for item in self.stages.values():
                if item["status"] == "running":
                    item.update(status=self.status, end=elapsed)
        if event == "finding_calibrated":
            stage = "snap"
        if stage and stage in self.stages:
            item = self.stages[stage]
            if data.get("lifecycle") == "output_retry":
                item["retry_start"] = elapsed
            if detail:
                item.update(detail=detail, updated=elapsed)
            if data.get("wait_s") is not None:
                item["wait_until"] = elapsed + data["wait_s"]
            elif detail:
                item.pop("wait_until", None)
            if data.get("counts"):
                self.counts.update(data["counts"])
        if not detail:
            return
        self.updated = elapsed
        kind = data.get("lifecycle")
        # Always retain stage changes. Coalesce frequent deltas and file counters.
        if kind in ("response.output_text.delta", "files", "clone", "model_thinking"):
            key = (stage, kind)
            if elapsed - self.last_log.get(key, -100) < 5:
                return
            self.last_log[key] = elapsed
        self.timeline.append(
            dict(
                seq=self.version,
                stage=stage or "audit",
                elapsed=elapsed,
                at=datetime.now(timezone.utc).isoformat(),
                message=detail,
            )
        )
        log.info("Audit %s +%.1fs [%s] %s", self.rid[:8], elapsed, stage or "audit", detail)

    def estimate(self, elapsed):
        if self.end is not None:
            return {"low": 0, "high": 0, "basis": "Finished"}
        if not self.telemetry:
            return None
        tokens = self.telemetry["tokens"]
        observed = [
            s["end"] - s["start"]
            for k, s in self.stages.items()
            if k in SPECIALISTS and "end" in s and "retry_start" not in s
        ]
        # Initial estimate only: tiny snapshots with little to review can take
        # seconds. Beyond a few thousand tokens, reasoning dominates input size.
        base = 0.35 if self.mock else min(100, 4 + tokens / 50) + tokens / 14000
        if observed:
            measured = max(0.2 if self.mock else 2, statistics.median(observed))
            # The first response is often an outlier among parallel reviewers.
            base = (base + measured) / 2 if len(observed) == 1 and tokens <= WARM else measured

        def remaining(stage, duration):
            state = self.stages.get(stage)
            if state and "end" in state:
                return 0
            if not state:
                return duration
            wait = max(0, state.get("wait_until", 0) - elapsed)
            if wait:
                return duration + wait
            return max(0, duration - (elapsed - state.get("retry_start", state["start"])))

        work = [remaining(k, base) for k in SPECIALISTS]
        # Parallel specialists overlap, except for a cache warm or a full input window.
        if tokens > IN_FLIGHT / 2:
            specialist = sum(work)
        elif (not self.mock and tokens >= CACHE_MIN) or tokens > WARM:
            specialist = work[0] + max(work[1:])
        else:
            specialist = max(work)
        judge = remaining("judge", base * 1.2)
        snap = remaining(
            "snap", 0.4 if self.mock else 4 * math.ceil(self.counts.get("findings", 1) / 16)
        )
        remaining_s = specialist + judge + snap
        if "snap" in self.stages and (not self.counts.get("findings") or "end" in self.stages["snap"]):
            return {"basis": "Finalizing report", "finishing": True}
        late = any(
            k in (*SPECIALISTS, "judge")
            and s["status"] == "running"
            and elapsed - s.get("retry_start", s["start"]) > base * 2
            and s.get("wait_until", 0) <= elapsed
            for k, s in self.stages.items()
        )
        if late or remaining_s <= 0:
            return {"basis": "Longer than estimated", "overdue": True}
        return {
            "low": max(1, math.floor(remaining_s * 0.55)),
            "high": math.ceil(remaining_s * 2),
            "basis": "Mock timings"
            if self.mock
            else "Observed pass times"
            if observed
            else "Context size estimate",
        }

    def snapshot(self):
        elapsed = self.end if self.end is not None else round(self.clock() - self.start, 2)
        return dict(
            status=self.status,
            version=self.version,
            elapsed=elapsed,
            updated=self.updated,
            stages={k: v.copy() for k, v in self.stages.items()},
            counts=self.counts.copy(),
            telemetry=self.telemetry,
            eta=self.estimate(elapsed),
            logs=list(self.timeline),
        )
