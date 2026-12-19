"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import * as Dialog from "@radix-ui/react-dialog";
import {
  BookOpen,
  History,
  ScanLine,
  X,
  Activity,
  Pause,
  Play,
} from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Health } from "@/lib/types";
import SoundControl from "./SoundControl";
import { usePaused, setPaused } from "./Effects";

export function Help({ children }: { children: React.ReactNode }) {
  return (
    <Dialog.Root>
      <Dialog.Trigger asChild>{children}</Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className="modal panel">
          <Dialog.Close className="close" aria-label="Close">
            <X />
          </Dialog.Close>
          <Dialog.Title>How RepoXray works</Dialog.Title>
          <Dialog.Description>
            Three reviewers share one numbered repository snapshot.
          </Dialog.Description>
          <h3>1. Pack the repository</h3>
          <p>
            RepoXray filters binaries, build output and common credential files.
            If source exceeds 3.5M estimated tokens, it prioritizes core files.
            A manifest lists omissions.
          </p>
          <h3>2. Compare independent reviews</h3>
          <p>
            Savant 1.4 checks defensive configuration, concurrency and API
            contracts. A fourth pass merges duplicates and explains rejected
            claims.
          </p>
          <h3>3. Check the evidence</h3>
          <p>
            Python compares each citation with the source. Snap 1.3 estimates
            impact, confidence and effort. A matching excerpt alone cannot prove
            a defect.
          </p>
          <hr />
          <p>
            Live reviews send source to SubQ. Only submit authorized code
            stripped of secrets. History and cited excerpts are saved on the
            server for this browser. The gallery contains saved live audits.
            Only mock runs use simulated reviews.
          </p>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export default function Header() {
  const path = usePathname();
  const paused = usePaused();
  const [mode, setMode] = useState("Connecting");
  useEffect(() => {
    api<Health>("health")
      .then((h) =>
        setMode(
          {
            mock: "Mock mode",
            live: "Live mode",
            showcase_only: "Showcase mode",
          }[h.mode],
        ),
      )
      .catch(() => setMode("Offline"));
  }, []);
  return (
    <header>
      <div className="top wrap flex items-center">
        <Link href="/" className="brand">
          <img src="/icon.svg" width={29} height={29} alt="" />
          RepoXray
        </Link>
        <nav>
          <Link href="/" aria-current={path === "/" ? "page" : undefined}>
            <ScanLine />
            New audit
          </Link>
          <Link
            href="/history"
            aria-current={path === "/history" ? "page" : undefined}
          >
            <History />
            History
          </Link>
        </nav>
        <div className="actions ml-auto">
          <div className="effects-controls">
            {path === "/" && (
              <button
                className="motion-toggle"
                type="button"
                onClick={() => setPaused(!paused)}
                aria-label={paused ? "Resume background" : "Pause background"}
                title={paused ? "Resume background" : "Pause background"}
              >
                {paused ? <Play /> : <Pause />}
              </button>
            )}
            <SoundControl />
          </div>
          <Help>
            <button aria-label="How it works">
              <BookOpen />
              <span>How it works</span>
            </button>
          </Help>
          <span className="mode" title="Current server mode">
            <Activity />
            {mode}
          </span>
        </div>
      </div>
    </header>
  );
}
