"use client";
import { use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import {
  ChartNoAxesCombined,
  FileCode2,
  GitCommitHorizontal,
  ListChecks,
  Network,
} from "lucide-react";
import type { Finding, Run } from "@/lib/types";
import { api, number } from "@/lib/api";
import { label } from "@/lib/risk";
import { RepoIcon } from "@/components/Showcase";
import ExportMenu from "@/components/ExportMenu";
import FindingsExplorer from "@/components/FindingsExplorer";
import TelemetryStrip from "@/components/TelemetryStrip";
import PipelineProgress, { AuditLog } from "@/components/PipelineProgress";
const loading = () => <div className="skeleton" />;
const EvidenceGraph = dynamic(() => import("@/components/EvidenceGraph"), {
  ssr: false,
  loading,
});
const CodeDiffViewer = dynamic(() => import("@/components/CodeDiffViewer"), {
  ssr: false,
  loading,
});
const TelemetryView = dynamic(() => import("@/components/TelemetryView"), {
  ssr: false,
  loading,
});
const InvestigatorDrawer = dynamic(
  () => import("@/components/InvestigatorDrawer"),
  { ssr: false, loading },
);
const tabs = [
  "Findings",
  "Evidence graph",
  "Code & diff",
  "Telemetry & judge log",
];
const icons = [ListChecks, Network, FileCode2, ChartNoAxesCombined];
const ids = ["findings", "graph", "code", "telemetry"];
export default function Page({
  params,
}: {
  params: Promise<{ runId: string }>;
}) {
  const { runId } = use(params);
  return <Audit key={runId} id={runId} />;
}
function Audit({ id }: { id: string }) {
  const [run, setRun] = useState<Run>(),
    [error, setError] = useState("");
  const [tab, setTab] = useState(0),
    [selected, setSelected] = useState(""),
    [active, investigate] = useState<Finding>();
  const load = useCallback(() => {
    api<Run>("runs/" + encodeURIComponent(id))
      .then(setRun)
      .catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => {
    load();
    function sync() {
      const p = new URLSearchParams(location.search);
      setTab(Math.max(0, ids.indexOf(p.get("view") || "")));
      setSelected(p.get("finding") || "");
    }
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, [load]);
  function navigate(i: number, f?: Finding) {
    const url = new URL(location.href);
    url.searchParams.set("view", ids[i]);
    if (f) {
      url.searchParams.set("finding", f.id);
      setSelected(f.id);
    }
    window.history.pushState(null, "", url);
    setTab(i);
    window.scrollTo({ top: 0 });
  }
  if (error || run?.status === "error")
    return (
      <div className="desk progress-body">
        <div className="empty" role="alert">
          {error ||
            (run?.error ===
            "Response truncated at the output budget. Try a smaller repository."
              ? "This audit reached the model’s reasoning and answer limit. Its log was saved. Start a new audit to use the updated limits and retry logic."
              : run?.error)}
          {error && (
            <button
              className="btn"
              onClick={() => {
                setError("");
                load();
              }}
            >
              Reconnect
            </button>
          )}
          <Link href="/">Return to launcher</Link>
        </div>
        {!!run?.unjudged_candidates?.length && (
          <section className="panel chart my-5">
            <h3>Unverified candidates ({run.unjudged_candidates.length})</h3>
            <p className="muted mb-4">
              These suggestions come from completed specialist passes. They have
              no consensus verdict, citation check or risk score.
            </p>
            {run.unjudged_candidates.map((item, index) => (
              <details className="py-2 wrap-anywhere" key={index}>
                <summary>{item.title}</summary>
                <p className="mint my-2">
                  {label(item.stage)} · {item.file_path}:{item.start_line}–
                  {item.end_line}
                </p>
                <p>{item.description}</p>
              </details>
            ))}
          </section>
        )}
        {run?.progress && <AuditLog progress={run.progress} id={id} />}
      </div>
    );
  if (!run) return <div className="desk mt-10 skeleton" />;
  const done = run.status === "completed",
    repo = run.manifest?.repo || run.repo || "Repository";
  const f = run.findings?.find((f) => f.id === selected) || run.findings?.[0];
  return (
    <main className="audit">
      <div className="desk run-heading">
        <RepoIcon repo={repo} />
        <div className="min-w-0">
          <h1>{repo}</h1>
          <div className="repo-info">
            {done && (
              <>
                <GitCommitHorizontal />
                {run.manifest.commit}
                <i />
                {number(run.manifest.files_included)} files
                <i />
              </>
            )}
            {run.showcase ? "Showcase / " : ""}
            {run.mode === "mock" ? "Simulated review" : "Live audit"}
          </div>
        </div>
        {done && <ExportMenu run={run} />}
      </div>
      {!done ? (
        <PipelineProgress run={run} done={load} />
      ) : (
        <>
          <TelemetryStrip t={run.telemetry} grade={run.health_grade} />
          <div className="desk content">
            {run.manifest.truncated_files.length > 0 && (
              <div className="notice">
                {number(run.manifest.truncated_files.length)} files omitted at
                the context limit.
                <button onClick={() => navigate(3)}>See manifest</button>
              </div>
            )}
            <div className="audit-tabs">
              {tabs.map((name, i) => {
                const Icon = icons[i];
                return (
                  <button
                    key={name}
                    aria-pressed={tab === i}
                    onClick={() => navigate(i)}
                  >
                    <Icon />
                    {name}
                    {!i && <small>{run.findings.length}</small>}
                  </button>
                );
              })}
            </div>
            {tab === 0 ? (
              <FindingsExplorer
                all={run.findings}
                inspect={(f) => navigate(2, f)}
                investigate={investigate}
              />
            ) : tab === 3 ? (
              <>
                {run.progress && <AuditLog progress={run.progress} id={id} />}
                <TelemetryView run={run} />
              </>
            ) : tab === 1 ? (
              <EvidenceGraph
                run={run}
                investigate={investigate}
                onCompiled={load}
              />
            ) : !f ? (
              <div className="empty">No findings to inspect.</div>
            ) : (
              <>
                <select
                  className="field finding-select"
                  aria-label="Selected finding"
                  value={f.id}
                  onChange={(e) =>
                    navigate(
                      2,
                      run.findings.find((x) => x.id === e.target.value),
                    )
                  }
                >
                  {run.findings.map((x) => (
                    <option key={x.id} value={x.id}>
                      {run.semgrep_rules?.[x.id]?.validation_method
                        ? "[CI rule] "
                        : ""}
                      {x.id}: {x.title}
                    </option>
                  ))}
                </select>
                <CodeDiffViewer
                  key={f.id}
                  run={run}
                  f={f}
                  investigate={investigate}
                  onCompiled={load}
                />
              </>
            )}
          </div>
          {active && (
            <InvestigatorDrawer
              run={run}
              f={active}
              close={() => investigate(undefined)}
            />
          )}
        </>
      )}
    </main>
  );
}
