"use client";
import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import * as Popover from "@radix-ui/react-popover";
import {
  ArrowRight,
  ChevronDown,
  Cpu,
  FileArchive,
  GitBranch,
  KeyRound,
  Link2,
  LoaderCircle,
  UploadCloud,
  ArrowUpRight,
} from "lucide-react";
import { siGithub } from "simple-icons";
import { api, keyHeader, memoryKey } from "@/lib/api";
import type { Health } from "@/lib/types";
import Showcase from "@/components/Showcase";
import { Threads, BlurText, spotlight } from "@/components/Effects";
import { Help } from "@/components/Header";

export default function Home() {
  const router = useRouter();
  const [zip, setZip] = useState(false),
    [file, setFile] = useState<File>();
  const [url, setUrl] = useState(""),
    [branch, setBranch] = useState("");
  const [key, setKey] = useState(""),
    [reveal, setReveal] = useState(false);
  const [drag, setDrag] = useState(false),
    [pending, setPending] = useState(false);
  const [error, setError] = useState(""),
    [health, setHealth] = useState<Health>();
  useEffect(() => {
    api<Health>("health")
      .then(setHealth)
      .catch(() => setError("Audit service unavailable. Check the backend."));
  }, []);
  function choose(f?: File) {
    if (!f) return;
    setFile(undefined);
    setZip(true);
    if (!f.name.toLowerCase().endsWith(".zip") || f.size > 50 * 1024 * 1024) {
      setError("Select a ZIP file up to 50 MB.");
      return;
    }
    setFile(f);
    setError("");
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (pending) return;
    const data = new FormData();
    if (zip) {
      if (!file) return setError("Choose a ZIP file first.");
      data.set("file", file);
    } else {
      if (!/^https:\/\/github\.com\/[\w-]+\/[\w.-]+\/?$/.test(url.trim()))
        return setError(
          "Enter a public repository URL: https://github.com/owner/repository",
        );
      data.set("url", url.trim());
      data.set("branch", branch.trim());
    }
    const secret = reveal && health?.mode !== "mock" ? key.trim() : "";
    if (health?.mode === "showcase_only" && !secret) {
      setReveal(true);
      setError(
        "Enter your SubQ API key for a live audit or open a showcase below.",
      );
      return;
    }
    setPending(true);
    setError("");
    try {
      const r = await api<{ run_id: string }>("audits/start", {
        method: "POST",
        body: data,
        headers: keyHeader(secret),
      });
      memoryKey(secret);
      setKey("");
      router.push(`/audit/${r.run_id}`);
    } catch (e) {
      setError((e as Error).message);
      setPending(false);
    }
  }
  return (
    <main className="home">
      <Threads />
      <div className="wrap relative">
        <div className="hero">
          <BlurText text="RepoXray" />
          <p>
            Three AI reviewers. One audit.{" "}
            <strong>Source-checked citations.</strong>
          </p>
        </div>
        <form
          onSubmit={submit}
          onPointerMove={spotlight}
          className={"launcher panel spotlight " + (drag ? "drag" : "")}
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node))
              setDrag(false);
          }}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            choose(e.dataTransfer.files[0]);
          }}
        >
          <div className="source-tabs" data-zip={zip}>
            <button
              type="button"
              aria-pressed={!zip}
              onClick={() => {
                setZip(false);
                setError("");
              }}
            >
              <svg viewBox="0 0 24 24" aria-hidden>
                <path d={siGithub.path} fill="currentColor" />
              </svg>
              GitHub URL
            </button>
            <button
              type="button"
              aria-pressed={zip}
              onClick={() => {
                setZip(true);
                setError("");
              }}
            >
              <FileArchive />
              Upload ZIP
            </button>
          </div>
          <div className="source-row">
            {zip || drag ? (
              <label className="source-input upload">
                <input
                  type="file"
                  accept=".zip"
                  aria-label="Upload repository ZIP"
                  onChange={(e) => choose(e.target.files?.[0])}
                />
                <UploadCloud />
                <span className="truncate">
                  {file?.name || "Drop a ZIP here or browse files"}
                </span>
                <small className="ml-auto">50 MB max</small>
              </label>
            ) : (
              <div key="url" className="source-input">
                <Link2 />
                <input
                  aria-label="Public GitHub repository URL"
                  type="text"
                  value={url}
                  autoComplete="off"
                  placeholder="https://github.com/owner/repository"
                  onChange={(e) => setUrl(e.target.value)}
                />
                <Popover.Root>
                  <Popover.Trigger
                    className="branch"
                    type="button"
                    aria-label={`Git branch: ${branch || "Default branch"}`}
                  >
                    <GitBranch />
                    <span>{branch || "Default branch"}</span>
                    <ChevronDown />
                  </Popover.Trigger>
                  <Popover.Portal>
                    <Popover.Content
                      className="popover panel"
                      align="end"
                      sideOffset={12}
                    >
                      <label>
                        Git branch
                        <input
                          className="field"
                          placeholder="Repository default"
                          value={branch}
                          onChange={(e) => setBranch(e.target.value)}
                          maxLength={200}
                        />
                      </label>
                      <Popover.Close className="btn mt-3">Done</Popover.Close>
                    </Popover.Content>
                  </Popover.Portal>
                </Popover.Root>
              </div>
            )}
            <button className="primary" disabled={pending}>
              {pending ? (
                <>
                  <LoaderCircle className="spin" />
                  Starting…
                </>
              ) : (
                <>
                  Start audit
                  <ArrowRight />
                </>
              )}
            </button>
          </div>
          <div className="launcher-meta">
            <button
              type="button"
              aria-expanded={reveal}
              onClick={() => setReveal(!reveal)}
            >
              <KeyRound />
              Use my own SubQ API key
              <ChevronDown />
            </button>
            <span>
              <Cpu />
              Savant 1.4 + Snap 1.3
            </span>
          </div>
          {reveal && (
            <div className="key">
              {health?.mode === "mock" ? (
                <p>
                  Mock mode uses local examples. Disable MOCK_SUBQ on the server
                  to use a SubQ key.
                </p>
              ) : (
                <>
                  <input
                    aria-label="SubQ API key"
                    className="field"
                    type="password"
                    autoComplete="off"
                    value={key}
                    placeholder="SubQ API key"
                    onChange={(e) => setKey(e.target.value)}
                  />
                  <p>
                    Held in memory for this tab. Live audits send source to
                    SubQ. Remove secrets before uploading.
                  </p>
                </>
              )}
            </div>
          )}
          {error && (
            <div className="notice" role="alert">
              {error}
            </div>
          )}
        </form>
        <Showcase />
        <section className="comparison panel">
          <div>
            <i className="matrix chunks" />
            <div>
              <h3>Chunked RAG</h3>
              <p>Retrieves isolated code fragments</p>
            </div>
          </div>
          <span className="vs">vs</span>
          <div>
            <i className="matrix" />
            <div>
              <h3>
                RepoXray single-pass <b>4M</b>
              </h3>
              <p>Reviews the full snapshot in context</p>
            </div>
          </div>
          <Help>
            <button>
              How it works
              <ArrowUpRight />
            </button>
          </Help>
        </section>
      </div>
    </main>
  );
}
