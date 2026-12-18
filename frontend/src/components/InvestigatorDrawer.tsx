"use client";
import { FormEvent, useEffect, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { GitFork, LoaderCircle, Send, X } from "lucide-react";
import Markdown from "react-markdown";
import { api, keyHeader, memoryKey } from "@/lib/api";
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
  useEffect(() => {
    api<Turn[]>(path)
      .then((t) => {
        setTurns(t);
        choose(t.at(-1)?.response_id || "");
      })
      .catch((e) => setError(e.message));
  }, [path]);
  const chain: Turn[] = [];
  let cursor = parent;
  while (cursor) {
    const t = turns.find((t) => t.response_id === cursor);
    if (!t || chain.includes(t)) break;
    chain.unshift(t);
    cursor = t.parent_response_id || "";
  }
  async function send(prompt: string, preset?: string) {
    if (!prompt.trim() || pending) return;
    setPending(true);
    setError("");
    try {
      const next = await api<Turn>(path, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...keyHeader(offline ? "" : key),
        },
        body: JSON.stringify({
          prompt,
          preset,
          parent_response_id: parent || null,
        }),
      });
      setTurns((ts) => [...ts, next]);
      choose(next.response_id);
      setText("");
      if (!offline) memoryKey(key);
    } catch (e) {
      setError((e as Error).message);
    } finally {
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
              disabled={pending}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">New branch from consensus</option>
              {turns.map((t, i) => (
                <option key={t.response_id} value={t.response_id}>
                  #{i + 1} {t.prompt.slice(0, 55)}
                </option>
              ))}
            </select>
          </div>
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
              <span className="meta">
                <LoaderCircle className="spin" /> Reviewing evidence…
              </span>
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
                disabled={pending}
                onClick={() => send(p, p)}
              >
                {p}
              </button>
            ))}
          </div>
          {error && <div className="notice">{error}</div>}
          {!offline && (
            <form onSubmit={submit}>
              {run.byok && (
                <input
                  type="password"
                  aria-label="SubQ key"
                  required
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
                required
              />
              <button
                className="primary mt-3"
                disabled={pending || !text.trim()}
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
