import {
  Code2,
  FileCode2,
  GitFork,
  MessagesSquare,
  ShieldCheck,
  ShieldQuestion,
} from "lucide-react";
import { agreement, label } from "@/lib/risk";
import type { Finding } from "@/lib/types";
export type Actions = {
  inspect: (f: Finding) => void;
  investigate: (f: Finding) => void;
};
export default function FindingCard({
  f,
  inspect,
  investigate,
}: { f: Finding } & Actions) {
  const ink = `var(--${f.severity})`;
  return (
    <article className="finding panel" style={{ borderLeftColor: ink }}>
      <div className="badges">
        <span style={{ color: ink }}>{label(f.severity)}</span>
        <span title={f.detected_by.map(label).join(", ")}>
          {agreement(f.agreement_count)}
        </span>
        <span
          className={f.evidence_verified ? "mint" : "amber"}
          title={f.match}
        >
          {f.evidence_verified ? <ShieldCheck /> : <ShieldQuestion />}
          {f.evidence_verified ? "VERIFIED" : "UNVERIFIED"}
        </span>
        {f.needs_human_review && <span className="amber">Needs review</span>}
        <b className="ml-auto">Risk {f.composite_risk_score}</b>
      </div>
      <h3>{f.title}</h3>
      <button className="filepath" onClick={() => inspect(f)}>
        <FileCode2 />
        {f.file_path}:{f.start_line}
        {f.end_line !== f.start_line ? `–${f.end_line}` : ""}
      </button>
      <p>{f.description}</p>
      <details className="calibration">
        <summary>Calibration & triage</summary>
        <dl>
          {[
            ["Real defect", `${Math.round(f.is_real_bug * 100)}%`],
            [
              "False positive risk",
              `${Math.round(f.false_positive_risk * 100)}%`,
            ],
            ["Impact", `${f.impact_score.toFixed(2)} / 3`],
            ["Impact confidence", `${Math.round(f.impact_confidence * 100)}%`],
            ["Effort", `${f.remediation_effort.toFixed(2)} / 3`],
            ["Urgency", label(f.fix_urgency)],
          ].map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
        <div>Flagged by: {f.detected_by.map(label).join(", ")}</div>
      </details>
      <div className="card-bottom">
        <div className="badges">
          <span title="Snap probability of a real bug">
            Snap {Math.round(f.is_real_bug * 100)}%
          </span>
          <span>
            <GitFork />
            {f.cross_file_hop_count}{" "}
            {f.cross_file_hop_count === 1 ? "hop" : "hops"}
          </span>
        </div>
        <div className="flex gap-2">
          <button className="btn" onClick={() => inspect(f)}>
            <Code2 />
            Inspect code
          </button>
          <button className="btn dive" onClick={() => investigate(f)}>
            <MessagesSquare />
            Deep-dive
          </button>
        </div>
      </div>
    </article>
  );
}
