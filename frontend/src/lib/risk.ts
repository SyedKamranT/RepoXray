import type { Finding } from "./types";
export const levels = ["critical", "high", "medium", "low"];
export const riskOrder = (a: Finding, b: Finding) =>
  b.composite_risk_score - a.composite_risk_score ||
  levels.indexOf(a.severity) - levels.indexOf(b.severity);
export const label = (s: string) =>
  s.replaceAll("_", " ").replace(/^./, (x) => x.toUpperCase());
export const agreement = (n: number) =>
  `${n}/3 ${["", "SOLO", "AGREE", "CONSENSUS"][n]}`;
