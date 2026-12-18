"use client";
import {
  Activity,
  CheckCircle2,
  Circle,
  Clock3,
  Download,
  LoaderCircle,
  Terminal,
  WifiOff,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, base, number } from "@/lib/api";
import type { AuditProgress, Run } from "@/lib/types";
import TelemetryStrip from "./TelemetryStrip";
import { playCue } from "./SoundControl";

const stages: Record<string, string> = {
  pack: "Pack repo",
  security: "Configuration",
  logic_concurrency: "Concurrency",
  architecture_drift: "Architecture",
  judge: "Consensus judge",
  verify: "Line verifier",
  snap: "Snap 1.3",
};
const duration = (seconds: number) => {
  const n = Math.max(0, Math.floor(seconds));
  return `${String(Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}`;
};
const estimate = (n: number, upper = false) =>
  n < 60
    ? `${Math.ceil(n)}s`
    : `${upper ? Math.ceil(n / 60) : Math.floor(n / 60)}m`;
const time = (at: string) =>
  new Date(at).toLocaleTimeString("en-GB", { hour12: false });

export function AuditLog({
  progress: p,
  id,
  live = false,
}: {
  progress: AuditProgress;
  id: string;
  live?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(true);
  useEffect(() => {
    const el = ref.current;
    if (el && follow && live) el.scrollTop = el.scrollHeight;
  }, [p.logs.at(-1)?.seq, follow, live]);
  function save() {
    const text = p.logs
      .map(
        (l) =>
          `${l.at} +${l.elapsed.toFixed(1)}s [${stages[l.stage] || "Audit"}] ${l.message}`,
      )
      .join("\n");
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.download = `repoxray-${id}.log`;
    a.href = url;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <section className="run-log panel">
      <div className="log-title">
        <h3>
          <Terminal />
          {live ? "Live activity" : "Audit activity"}
        </h3>
        {live ? (
          <label>
            <input
              type="checkbox"
              checked={follow}
              onChange={(e) => setFollow(e.target.checked)}
            />
            Follow
          </label>
        ) : (
          <span className="muted">{duration(p.elapsed)} elapsed</span>
        )}
        <button onClick={save} disabled={!p.logs.length}>
          <Download />
          Save log
        </button>
      </div>
      <div
        ref={ref}
        className="log-lines"
        tabIndex={0}
        role="log"
        aria-label="Audit events"
        aria-live={live ? "polite" : "off"}
      >
        {p.logs.map((l) => (
          <div key={l.seq}>
            <time dateTime={l.at} title={l.at}>
              {time(l.at)}
            </time>
            <b>{stages[l.stage] || "Audit"}</b>
            <span>{l.message}</span>
          </div>
        ))}
        {!p.logs.length && <p>Waiting for the first server event…</p>}
      </div>
    </section>
  );
}

export default function PipelineProgress({
  run,
  done,
}: {
  run: Run;
  done: () => void;
}) {
  const id = run.run_id;
  const [p, setP] = useState(run.progress);
  const [connection, setConnection] = useState("Connecting");
  const [received, setReceived] = useState(Date.now);
  const [now, setNow] = useState(Date.now);
  const [cancel, setCancel] = useState("Cancel audit");
  const [warning, setWarning] = useState("");
  useEffect(() => {
    let disposed = false,
      refreshing = false,
      lastStream = 0,
      finished = false;
    const url = `audits/${encodeURIComponent(id)}`;
    let latest = -1;
    const s = new EventSource(`${base}/api/${url}/stream`, {
      withCredentials: true,
    });
    function finish(status?: string) {
      if (disposed || finished) return;
      finished = true;
      if (status === "completed" || status === "error")
        playCue(status === "completed" ? "finish" : "error");
      s.close();
      done();
    }
    function update(data: AuditProgress, stream: boolean) {
      if (disposed || finished) return;
      if (data.status !== "running") {
        finish(data.status);
        return;
      }
      if (!data.stages || data.elapsed < latest) return;
      const at = Date.now();
      if (stream) lastStream = at;
      else if (at - lastStream < 6000) return;
      latest = data.elapsed;
      setP(data);
      setNow(at);
      setReceived(at);
      setConnection(stream ? "Live stream" : "Status polling");
    }
    async function check() {
      if (disposed || finished || refreshing || Date.now() - lastStream < 6500)
        return;
      refreshing = true;
      try {
        const response = await fetch(`${base}/api/${url}/progress`, {
          credentials: "include",
          cache: "no-store",
          signal: AbortSignal.timeout(6000),
        });
        if (response.status === 404 || response.status === 403) {
          finish();
          return;
        }
        if (!response.ok) throw Error();
        const snapshot: AuditProgress = await response.json();
        update(snapshot, false);
      } catch {
        if (!disposed && !finished && Date.now() - lastStream > 6500)
          setConnection("Reconnecting");
      } finally {
        refreshing = false;
      }
    }
    s.addEventListener("progress_snapshot", (e) =>
      update(JSON.parse(e.data), true),
    );
    s.addEventListener("audit_completed", () => finish("completed"));
    s.addEventListener("audit_error", () => finish("error"));
    s.onerror = () => {
      if (!finished && !disposed) {
        lastStream = 0;
        setConnection("Reconnecting");
        void check();
      }
    };
    const tick = setInterval(() => setNow(Date.now()), 1000);
    const recovery = setInterval(check, 4000);
    void check();
    return () => {
      disposed = true;
      s.close();
      clearInterval(tick);
      clearInterval(recovery);
    };
  }, [id, done]);
  async function stop() {
    if (
      !confirm(
        "Cancel this audit? Completed requests may still count toward your allowance.",
      )
    )
      return;
    setCancel("Cancelling…");
    try {
      await api(`audits/${encodeURIComponent(id)}/cancel`, {
        method: "POST",
        signal: AbortSignal.timeout(10000),
      });
    } catch (e) {
      setWarning((e as Error).message);
      setCancel("Cancel audit");
    }
  }
  const lag = Math.max(0, (now - received) / 1000);
  const elapsed = p
    ? p.elapsed + lag
    : Math.max(0, (now - Date.parse(run.created_at)) / 1000);
  const complete = Object.values(p?.stages || {}).filter(
    (x) => x.status === "done",
  ).length;
  const eta = p?.eta;
  const stale = lag > 10 || connection === "Reconnecting";
  const etaLabel = stale
    ? "Reconnecting"
    : !eta
      ? "Estimating…"
      : eta.finishing
        ? "Finishing…"
        : eta.overdue
          ? "Over estimate"
          : eta.low === eta.high
            ? estimate(eta.high!)
            : `${estimate(eta.low!)} – ${estimate(eta.high!, true)}`;
  const counts = p?.counts;
  const quiet = p && elapsed - p.updated > 25;
  return (
    <>
      <TelemetryStrip t={p?.telemetry} />
      <div className="desk progress-body">
        <div className="progress-heading">
          <h2>Audit in progress</h2>
          <span className={stale ? "amber" : "mint"}>
            {stale ? <WifiOff /> : <Activity />}
            {stale ? "Reconnecting" : connection}
          </span>
          <button
            className="btn"
            onClick={stop}
            disabled={cancel !== "Cancel audit"}
          >
            {cancel}
          </button>
        </div>
        <section className="run-stats panel">
          <div>
            <small>Stages complete</small>
            <b>{complete} / 7</b>
          </div>
          <div>
            <small>Elapsed</small>
            <b>{duration(elapsed)}</b>
          </div>
          <div title={eta?.basis}>
            <small>Est. remaining</small>
            <b>{etaLabel}</b>
          </div>
          <div>
            <small>
              {counts?.findings != null ? "Findings scored" : "Files scanned"}
            </small>
            <b>
              {counts?.findings != null
                ? `${counts.calibrated || 0} / ${counts.findings}`
                : counts?.total != null
                  ? `${number(counts.scanned)} / ${number(counts.total)}`
                  : "—"}
            </b>
          </div>
        </section>
        <div className="progress-note">
          <Clock3 />
          {stale
            ? "Connection interrupted. Checking saved progress automatically."
            : p
              ? `Server update ${Math.floor(lag)}s ago. ${eta?.overdue ? "The current pass is taking longer than estimated." : eta ? `${eta.basis}. Timing varies with provider load.` : "The estimate appears after packing."}`
              : "Connecting to the audit server…"}
        </div>
        {quiet && !stale && (
          <p className="notice">
            The worker is connected. No new stage output for{" "}
            {duration(elapsed - p.updated)}.{" "}
            {p.stages.pack?.status === "running"
              ? "The packer is still processing the repository."
              : p.stages.snap
                ? "Waiting for scoring or report storage."
                : p.stages.verify
                  ? "Checking citations."
                  : "Savant can spend several minutes reasoning before it sends text."}
          </p>
        )}
        {warning && <p className="notice">{warning}</p>}
        <div className="progress-grid">
          <section className="stage-list panel">
            <h3>Pipeline</h3>
            {Object.entries(stages).map(([key, label]) => {
              const state = p?.stages[key],
                active = state?.status === "running",
                wait = (state?.wait_until || 0) - elapsed;
              return (
                <div
                  className={`stage-row ${active ? "working" : state ? "finished" : ""}`}
                  key={key}
                >
                  {active ? (
                    <LoaderCircle className="spin" />
                  ) : state ? (
                    <CheckCircle2 />
                  ) : (
                    <Circle />
                  )}
                  <div>
                    <strong>{label}</strong>
                    {state?.detail && (
                      <p>
                        {state.detail}
                        {wait > 0 ? ` (${Math.ceil(wait)}s)` : ""}
                      </p>
                    )}
                  </div>
                  <time>
                    {state
                      ? duration((state.end ?? elapsed) - state.start)
                      : "—"}
                  </time>
                </div>
              );
            })}
          </section>
          {p ? (
            <AuditLog progress={p} id={id} live />
          ) : (
            <div className="skeleton" />
          )}
        </div>
      </div>
    </>
  );
}
