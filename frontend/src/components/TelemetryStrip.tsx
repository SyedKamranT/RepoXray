import type { Telemetry } from "@/lib/types";
import { compact, money, number, pct } from "@/lib/api";
export default function TelemetryStrip({
  t,
  grade,
}: {
  t?: Telemetry;
  grade?: string;
}) {
  return (
    <div className="telemetry">
      <div className="desk">
        <div title={t ? number(t.tokens) + " estimated tokens" : ""}>
          <span>Context</span>
          <b>
            {t ? compact(t.tokens) : "—"} <small>/ 4.0M</small>
          </b>
          <div className="meter">
            <i style={{ transform: `scaleX(${(t?.tokens ?? 0) / 4000000})` }} />
          </div>
        </div>
        <div>
          <span>Cache hit</span>
          <b>{pct(t?.cache_hit)}</b>
        </div>
        <div title="Time to first text token">
          <span>TTFT</span>
          <b>{t?.ttft ? `${t.ttft.toFixed(2)}s` : "—"}</b>
        </div>
        <div>
          <span>Reasoning tokens</span>
          <b>{t ? number(t.reasoning_tokens) : "—"}</b>
        </div>
        <div>
          <span>Evidence verified</span>
          <b className="mint">{pct(t?.verified_pct)}</b>
        </div>
        <div>
          <span>Health grade</span>
          <b className={grade}>{grade || "—"}</b>
        </div>
        <div>
          <span>Est. post-preview</span>
          <b>
            {t ? money(t.cost) : "—"}{" "}
            <small className="mint">$0.00 Preview</small>
          </b>
        </div>
      </div>
    </div>
  );
}
