"use client";
import { useState, useEffect, useRef } from "react";
import {
  Check,
  Copy,
  MessagesSquare,
  ShieldCheck,
  ShieldQuestion,
} from "lucide-react";
import type { Finding, Run, CIRule } from "@/lib/types";
import { api, keyHeader, memoryKey } from "@/lib/api";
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
  run,
  onCompiled,
  initial,
  investigate,
}: {
  f: Finding;
  run: Run;
  onCompiled: () => void;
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
          <div className="flex flex-wrap gap-4">
            {["Source", "Unified", "Split", "Compile CI Rule (Semgrep)"].map(
              (m) => (
                <button
                  key={m}
                  aria-pressed={mode === m}
                  onClick={() => setMode(m)}
                >
                  {m}
                </button>
              ),
            )}
          </div>
          {mode === "Source" ? (
            <span className={f.evidence_verified ? "mint" : "amber"}>
              {f.evidence_verified ? <ShieldCheck /> : <ShieldQuestion />}
              Citation: {f.match}
            </span>
          ) : mode.startsWith("Compile") ? null : (
            f.fix_diff && (
              <button onClick={copyPatch}>
                {copy === "Copied" ? <Check /> : <Copy />}
                {copy}
              </button>
            )
          )}
        </div>
        {mode.startsWith("Compile") ? (
          <RuleView run={run} f={f} onCompiled={onCompiled} />
        ) : mode === "Source" ? (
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

function RuleView({
  run,
  f,
  onCompiled,
}: {
  run: Run;
  f: Finding;
  onCompiled: () => void;
}) {
  const [pending, setPending] = useState(false),
    [error, setError] = useState(""),
    [copy, setCopy] = useState("Copy YAML");
  const [key, setKey] = useState(memoryKey());
  const [result, setResult] = useState<CIRule>();
  const rule = run.semgrep_rules?.[f.id] ?? result;
  async function compile() {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      const data = await api<CIRule>(
        `runs/${run.run_id}/findings/${encodeURIComponent(f.id)}/semgrep`,
        {
          method: "POST",
          headers: keyHeader(run.byok ? key : ""),
        },
      );
      if (run.byok) memoryKey(key);
      setResult(data);
      onCompiled();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPending(false);
    }
  }
  if (!f.evidence_verified)
    return <div className="empty">A verified source citation is required.</div>;
  if (!rule && (run.showcase || run.mode === "mock"))
    return (
      <div className="empty">
        {run.showcase
          ? "Select a finding marked [CI rule] in Code & diff to view its saved YAML."
          : "Rule compilation requires a live audit."}
      </div>
    );
  if (!rule)
    return (
      <div className="rule-details">
        <p>
          Compile once with Savant using the full audit context. Running the
          exported rule locally uses no model tokens.
        </p>
        {run.byok && (
          <input
            className="field"
            type="password"
            autoComplete="off"
            placeholder="Original SubQ key"
            aria-label="SubQ key"
            value={key}
            onChange={(e) => setKey(e.target.value)}
          />
        )}
        <button
          className="btn dive"
          disabled={pending || (run.byok && !key.trim())}
          onClick={compile}
        >
          {pending ? "Compiling and validating…" : "Compile with Savant"}
        </button>
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
      </div>
    );
  if (!rule.validation_method)
    return (
      <div className="rule-details">
        Manual review required. {rule.explanation}
      </div>
    );
  return (
    <div className="rule-view">
      <div className="rule-details">
        <div className="flex flex-wrap items-center gap-3">
          <strong className="mint">
            VALIDATED ·{" "}
            {rule.validation_method === "semgrep_cli"
              ? "Semgrep CLI"
              : "YAML structure only"}
          </strong>
          <span>{rule.enforceability} enforceability</span>
          <button
            className="btn ml-auto"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(rule.yaml_content);
                setCopy("Copied");
              } catch {
                setCopy("Copy failed");
              }
            }}
          >
            <Copy />
            {copy}
          </button>
        </div>
        <p>{rule.explanation}</p>
      </div>
      <Source path="repoxray-rules.yml" text={rule.yaml_content} f={f} />
      <div className="rule-details">
        <code>semgrep --config repoxray-rules.yml .</code>
        <p>
          Download the bundle from Export. Review matches before adding{" "}
          <code>--error</code> to block CI.
        </p>
      </div>
    </div>
  );
}
