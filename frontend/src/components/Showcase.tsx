"use client";
import Link from "next/link";
import {
  ArrowUpRight,
  Boxes,
  CheckCheck,
  FileCode2,
  Layers3,
  ShieldCheck,
  Zap,
} from "lucide-react";
import { siFastapi, siGin, siHono, siTypescript, siPython } from "simple-icons";
import { useEffect, useState } from "react";
import { api, compact, number, pct } from "@/lib/api";
import type { Summary } from "@/lib/types";
import { spotlight } from "./Effects";

export function RepoIcon({ repo }: { repo: string }) {
  const logo =
    repo === "fastapi/fastapi"
      ? siFastapi
      : repo === "gin-gonic/gin"
        ? siGin
        : repo === "honojs/hono"
          ? siHono
          : repo === "Textualize/rich"
            ? siPython
            : repo === "sindresorhus/p-queue"
              ? siTypescript
              : null;
  return (
    <span className={"repo-icon " + logo?.slug}>
      {logo ? (
        <svg viewBox="0 0 24 24" aria-hidden>
          <path fill="currentColor" d={logo.path} />
        </svg>
      ) : (
        <Boxes />
      )}
    </span>
  );
}
export default function Showcase({ history = false }: { history?: boolean }) {
  const [items, setItems] = useState<Summary[]>();
  const [error, setError] = useState("");
  function load() {
    setError("");
    api<Summary[]>(history ? "runs" : "showcase")
      .then((data) =>
        setItems(history ? data : data.sort((a, b) => b.tokens - a.tokens)),
      )
      .catch((e) => setError(e.message));
  }
  useEffect(load, [history]);
  useEffect(() => {
    if (!history || !items?.some((item) => item.status === "running")) return;
    const timeout = setTimeout(load, 5000);
    return () => clearTimeout(timeout);
  }, [items, history]);
  return (
    <section className="showcase">
      {!history && (
        <div className="section-title">
          <h2>
            <Layers3 />
            Showcase audits
          </h2>
          <span>
            <Zap />
            Instant results, no API key needed
          </span>
        </div>
      )}
      {error ? (
        <div className="notice">
          {error} <button onClick={load}>Retry</button>
        </div>
      ) : items?.length === 0 ? (
        <div className="empty">
          {history
            ? "Your completed and in-progress audits will appear here."
            : "No snapshots installed."}
          <Link href="/">New audit</Link>
        </div>
      ) : (
        <div className="gallery">
          {items
            ? items.map((s) => (
                <Link
                  key={s.run_id}
                  href={`/audit/${s.run_id}`}
                  className="repo panel spotlight"
                  onPointerMove={spotlight}
                >
                  <div className="flex items-center gap-3">
                    <RepoIcon repo={s.repo} />
                    <div className="min-w-0">
                      <h3 title={s.repo}>{s.repo}</h3>
                      <div className="repo-info">
                        <FileCode2 />
                        {s.status === "running" && !s.tokens ? (
                          "Preparing snapshot…"
                        ) : (
                          <>
                            {number(s.files)} files <i />
                            {compact(s.tokens)} tokens
                          </>
                        )}
                      </div>
                    </div>
                    <ArrowUpRight className="open ml-auto" />
                  </div>
                  <div className="repo-stats">
                    {s.grade ? (
                      <>
                        <span
                          className="meta"
                          title={`${s.consensus} findings with 3/3 consensus`}
                        >
                          <CheckCheck />
                          {s.consensus} unanimous
                        </span>
                        <span className="meta">
                          <ShieldCheck />
                          {pct(s.verified)} verified
                        </span>
                        <strong
                          title={"Health grade " + s.grade}
                          className={`grade ${s.grade}`}
                        >
                          {s.grade}
                        </strong>
                      </>
                    ) : (
                      <span>
                        {s.status === "running"
                          ? `Running · ${s.stages_done ?? 0}/7 stages complete`
                          : s.status}
                      </span>
                    )}
                  </div>
                  {history && (
                    <div className="muted mt-3">
                      {new Date(s.created_at).toLocaleString()} / {s.mode}
                    </div>
                  )}
                </Link>
              ))
            : [0, 1, 2].map((n) => <div className="skeleton" key={n} />)}
        </div>
      )}
    </section>
  );
}
