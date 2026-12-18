"use client";
import { useState, useEffect, useRef } from "react";
import {
  Check,
  Copy,
  MessagesSquare,
  ShieldCheck,
  ShieldQuestion,
} from "lucide-react";
import type { Finding } from "@/lib/types";
import type { ThemedToken } from "shiki";

const languages: Record<string, string> = {
  ts: "ts",
  tsx: "tsx",
  js: "js",
  jsx: "jsx",
  mjs: "js",
  py: "python",
  go: "go",
  rs: "rust",
  rb: "ruby",
  java: "java",
  kt: "kotlin",
  cpp: "cpp",
  c: "c",
  cs: "csharp",
  php: "php",
  json: "json",
  yaml: "yaml",
  yml: "yaml",
  sh: "shell",
  sql: "sql",
  toml: "toml",
  md: "md",
  css: "css",
  html: "html",
  swift: "swift",
  diff: "diff",
};
function Source({
  text,
  start = 1,
  f,
  path,
  patch = false,
}: {
  text: string;
  start?: number;
  f: Finding;
  path: string;
  patch?: boolean;
}) {
  const [tokens, setTokens] = useState<ThemedToken[][]>();
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => {
    let current = true;
    const ext = patch ? "diff" : path.split(".").pop() || "";
    setTokens(undefined);
    if (text.length < 240000)
      import("shiki")
        .then(async (shiki) => {
          const lang =
            (languages[ext] as import("shiki").BundledLanguage) || "text";
          const r = await shiki.codeToTokens(text, {
            lang,
            theme: "github-dark-default",
          });
          if (current) setTokens(r.tokens);
        })
        .catch(() => {});
    const el = box.current;
    if (el)
      el.scrollTop = Math.max(
        0,
        ((path === f.file_path && !patch ? f.start_line : start) - start - 6) *
          23,
      );
    return () => {
      current = false;
    };
  }, [text, start, f, path, patch]);
  return (
    <pre
      ref={box}
      className="source-code"
      onScroll={(e) => {
        const target = e.currentTarget;
        if (target.parentElement?.classList.contains("split")) {
          const sibling =
            target.nextElementSibling || target.previousElementSibling;
          if (sibling && sibling.scrollTop !== target.scrollTop)
            sibling.scrollTop = target.scrollTop;
        }
      }}
    >
      {text.split("\n").map((line, i) => {
        const n = i + start;
        const color = patch
          ? line.startsWith("+")
            ? "added"
            : line.startsWith("-")
              ? "deleted"
              : ""
          : path === f.file_path && n >= f.start_line && n <= f.end_line
            ? "cited"
            : "";
        return (
          <div key={i} className={color}>
            <i>{n}</i>
            <code>
              {tokens?.[i]?.map((t, j) => (
                <span style={{ color: t.color }} key={j}>
                  {t.content}
                </span>
              )) ?? line}
            </code>
          </div>
        );
      })}
    </pre>
  );
}

function splitPatch(diff: string) {
  const before: string[] = [],
    after: string[] = [];
  const rows = diff.trimEnd().split("\n");
  for (let i = 0; i < rows.length;) {
    const s = rows[i];
    if (s.startsWith("--- a/") || s.startsWith("-") || s.startsWith("+")) {
      const a: string[] = [],
        b: string[] = [];
      while (rows[i]?.startsWith("-")) a.push(rows[i++]);
      while (rows[i]?.startsWith("+")) b.push(rows[i++]);
      for (let j = 0; j < Math.max(a.length, b.length); j++) {
        before.push(a[j] || "");
        after.push(b[j] || "");
      }
    } else {
      before.push(s);
      after.push(s);
      i++;
    }
  }
  return [before.join("\n"), after.join("\n")];
}

export default function CodeDiffViewer({
  f,
  initial,
  investigate,
}: {
  f: Finding;
  initial?: string;
  investigate: (f: Finding) => void;
}) {
  const [path, setPath] = useState(
    initial && Object.hasOwn(f.sources, initial) ? initial : f.file_path,
  );
  const [mode, setMode] = useState("Source"),
    [copy, setCopy] = useState("Copy patch");
  const snippet = f.sources[path];
  async function copyPatch() {
    try {
      await navigator.clipboard.writeText(f.fix_diff);
      setCopy("Copied");
    } catch {
      setCopy("Copy failed");
    }
    setTimeout(() => setCopy("Copy patch"), 1800);
  }
  return (
    <div className="viewer">
      <div className="viewer-title">
        <h3>{f.title}</h3>
        <button className="btn dive" onClick={() => investigate(f)}>
          <MessagesSquare />
          Deep-dive
        </button>
      </div>
      <div className="file-tabs">
        {Array.from(new Set([f.file_path, ...Object.keys(f.sources)])).map(
          (p) => (
            <button
              key={p}
              aria-pressed={p === path && mode === "Source"}
              onClick={() => {
                setPath(p);
                setMode("Source");
              }}
            >
              {p}
            </button>
          ),
        )}
      </div>
      <div className="panel code-panel">
        <div className="toolbar">
          <div className="flex gap-4">
            {["Source", "Unified", "Split"].map((m) => (
              <button
                key={m}
                aria-pressed={mode === m}
                onClick={() => setMode(m)}
              >
                {m}
              </button>
            ))}
          </div>
          {mode === "Source" ? (
            <span className={f.evidence_verified ? "mint" : "amber"}>
              {f.evidence_verified ? <ShieldCheck /> : <ShieldQuestion />}
              Citation: {f.match}
            </span>
          ) : (
            f.fix_diff && (
              <button onClick={copyPatch}>
                {copy === "Copied" ? <Check /> : <Copy />}
                {copy}
              </button>
            )
          )}
        </div>
        {mode === "Source" ? (
          snippet ? (
            <Source
              text={snippet.code}
              start={snippet.start}
              path={path}
              f={f}
            />
          ) : (
            <div className="empty">No source matches this citation.</div>
          )
        ) : !f.fix_diff ? (
          <div className="empty">
            No validated local patch. See the remediation guidance below.
          </div>
        ) : mode === "Unified" ? (
          <Source text={f.fix_diff} path={path} f={f} patch />
        ) : (
          <div className="split">
            {splitPatch(f.fix_diff).map((text, i) => (
              <Source key={i} text={text} path={path} f={f} patch />
            ))}
          </div>
        )}
      </div>
      {!f.evidence_verified && (
        <div className="notice">
          Unverified excerpt: <code>{f.verbatim_excerpt}</code>
        </div>
      )}
      <div className="guidance">
        <h3>Remediation</h3>
        <p>{f.fix_guidance}</p>
        <h3>Failure scenario</h3>
        <p>{f.attack_or_failure_scenario}</p>
      </div>
    </div>
  );
}
