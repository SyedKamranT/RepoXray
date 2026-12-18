"use client";
import { FormEvent, useEffect, useRef, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { GitFork, LoaderCircle, Send, X } from "lucide-react";
import Markdown from "react-markdown";
import { api, compact, keyHeader, memoryKey } from "@/lib/api";
import { investigate } from "@/lib/investigation";
import type { Run, Finding, Turn } from "@/lib/types";

export default function InvestigatorDrawer({
  run,
  f,
  close,
}: {
  run: Run;
  f: Finding;
  close: () => void;
}) {
  const path = `runs/${run.run_id}/findings/${encodeURIComponent(f.id)}/investigate`;
  const [turns, setTurns] = useState<Turn[]>([]),
    [parent, choose] = useState("");
  const [text, setText] = useState(""),
    [key, setKey] = useState(memoryKey());
  const [error, setError] = useState(""),
    [pending, setPending] = useState(false);
  const offline = run.showcase || run.mode === "mock";
  const [loading, setLoading] = useState(true);
  const [scope, setScope] = useState<"finding" | "full">(
    run.manifest.tokens > 1400000 ? "finding" : "full",
  );
  const [status, setStatus] = useState(""),
    [partial, setPartial] = useState(""),
    [question, setQuestion] = useState("");
  const [seconds, setSeconds] = useState(0),
    [silent, setSilent] = useState(false);
  const active = useRef<AbortController | null>(null),
    last = useRef(0);
  const anchor = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const controller = new AbortController();
    api<Turn[]>(path, { signal: controller.signal })
      .then((t) => {
        if (controller.signal.aborted) return;
        setTurns(t);
        choose(t.at(-1)?.response_id || "");
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => {
      controller.abort();
      active.current?.abort();
    };
  }, [path]);
  useEffect(() => {
    if (!pending) return;
    const start = Date.now();
    anchor.current?.scrollIntoView({ block: "nearest" });
    const timer = setInterval(() => {
      setSeconds(Math.floor((Date.now() - start) / 1000));
      setSilent(Date.now() - last.current > 12000);
    }, 1000);
    return () => clearInterval(timer);
  }, [pending]);
  const chain: Turn[] = [];
  let cursor = parent;
  while (cursor) {
    const t = turns.find((t) => t.response_id === cursor);
    if (!t || chain.includes(t)) break;
    chain.unshift(t);
    cursor = t.parent_response_id || "";
  }
  const currentScope = parent ? (chain.at(-1)?.scope ?? "full") : scope;
  async function send(prompt: string, preset?: string) {
    if (!prompt.trim() || pending || loading || active.current) return;
    if (!offline && run.byok && !key.trim()) {
      setError("Enter your original SubQ key below.");
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    last.current = Date.now();
    setSeconds(0);
    setSilent(false);
    setStatus("Connecting to Investigator…");
    setPartial("");
    setQuestion(prompt);
    setPending(true);
    setError("");
    try {
      const next = await investigate(
        path,
        {
          method: "POST",
          signal: controller.signal,
          headers: {
            "Content-Type": "application/json",
            ...keyHeader(!offline && run.byok ? key : ""),
          },
          body: JSON.stringify({
            prompt,
            preset,
            scope: offline ? undefined : currentScope,
            parent_response_id: parent || null,
          }),
        },
        (event) => {
          last.current = Date.now();
          setSilent(false);
          if (event.type === "status") setStatus(event.message);
          if (event.type === "text") {
            setStatus("Writing answer…");
            setPartial((prev) => prev + event.text);
          }
        },
      );
      setTurns((ts) => [...ts, next]);
      choose(next.response_id);
      if (!preset) setText("");
      if (!offline && run.byok) memoryKey(key);
    } catch (e) {
      setError(
        controller.signal.aborted
          ? "Stopped. Submitted requests may still count toward your allowance."
          : (e as Error).message,
      );
    } finally {
      active.current = null;
      setPending(false);
    }
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    send(text);
  }
  return (
    <Dialog.Root open onOpenChange={(v) => !v && close()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className="drawer investigator">
          <Dialog.Close className="close" aria-label="Close">
            <X />
          </Dialog.Close>
          <Dialog.Title>Investigator</Dialog.Title>
          <Dialog.Description>
            {f.id} / {f.title}
          </Dialog.Description>
          <div className="branch-select">
            <GitFork />
            <select
              aria-label="Branch from"
              className="field"
              value={parent}
              disabled={pending || loading}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">
                {loading ? "Loading history…" : "New branch"}
              </option>
              {turns.map((t, i) => (
                <option key={t.response_id} value={t.response_id}>
                  #{i + 1} {t.prompt.slice(0, 55)}
                </option>
              ))}
            </select>
          </div>
          {!offline && (
            <div className="investigation-scope">
              <div role="group" aria-label="Evidence scope">
                {(["finding", "full"] as const).map((value) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={currentScope === value}
                    disabled={pending || loading}
                    onClick={() => {
                      if (value !== currentScope) {
                        choose("");
                        setScope(value);
                        setError("");
                      }
                    }}
                  >
                    {value === "finding" ? "Quick · finding" : "Full audit"}
                  </button>
                ))}
              </div>
              <p>
                {currentScope === "finding"
                  ? "Uses saved evidence and nearby code with low reasoning effort."
                  : `Uses the original ${compact(run.manifest.tokens)}-token snapshot and consensus. This may take several minutes.`}{" "}
                {parent ? "Switching scope starts a new branch." : ""}
              </p>
            </div>
          )}
          {offline && (
            <p className="offline">
              Offline example. Presets use the saved finding. Live runs support
              custom questions and runnable tests.
            </p>
          )}
          <div className="chat" aria-live="polite">
            {chain.map((t) => (
              <section key={t.response_id}>
                <h3>{t.prompt}</h3>
                {!offline && (
                  <small className="muted">
                    {t.scope === "finding" ? "Quick · finding" : "Full audit"}
                    {t.elapsed != null && ` · ${t.elapsed.toFixed(1)}s`}
                  </small>
                )}
                <Markdown
                  skipHtml
                  components={{
                    img: () => null,
                    a: ({ children }) => <span>{children}</span>,
                  }}
                >
                  {t.answer_markdown}
                </Markdown>
              </section>
            ))}
            {pending && (
              <div className="investigator-progress" ref={anchor}>
                <h3>{question}</h3>
                <p className="muted text-xs mb-2">
                  Keep this drawer open. Closing it stops the request.
                </p>
                <div className="flex gap-2 items-center">
                  <LoaderCircle className="spin mint" />
                  <span role="status">
                    {silent
                      ? "No recent server update. Still waiting…"
                      : status}
                  </span>
                  <time className="mono ml-auto" aria-live="off">
                    {Math.floor(seconds / 60)}:
                    {String(seconds % 60).padStart(2, "0")}
                  </time>
                  <button
                    className="btn"
                    onClick={() => active.current?.abort()}
                  >
                    Stop
                  </button>
                </div>
                {partial && (
                  <div className="draft" aria-live="off">
                    {partial}
                  </div>
                )}
              </div>
            )}
          </div>
          <div className="presets">
            {[
              "Trace failure path",
              offline ? "Regression test plan" : "Generate regression test",
              "Explain root cause",
              "Draft PR comment",
            ].map((p) => (
              <button
                key={p}
                className="btn"
                disabled={pending || loading}
                onClick={() => send(p, p)}
              >
                {p}
              </button>
            ))}
          </div>
          {error && (
            <div className="notice" role="alert">
              {error}
            </div>
          )}
          {!offline && (
            <form onSubmit={submit}>
              {run.byok && (
                <input
                  type="password"
                  aria-label="SubQ key"
                  required
                  disabled={pending}
                  className="field mb-3"
                  autoComplete="off"
                  value={key}
                  onChange={(e) => setKey(e.target.value)}
                  placeholder="Original SubQ key"
                />
              )}
              <textarea
                className="field"
                placeholder="Ask about this finding…"
                value={text}
                onChange={(e) => setText(e.target.value)}
                maxLength={4000}
                disabled={pending}
                required
              />
              <button
                className="primary mt-3"
                disabled={pending || loading || !text.trim()}
              >
                <Send />
                Send
              </button>
            </form>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
