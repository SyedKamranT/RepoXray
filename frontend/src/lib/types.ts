export type Mode = "live" | "mock" | "showcase_only";
export type Health = { mode: Mode; key_configured: boolean };
export type Summary = {
  stages_done?: number;
  run_id: string;
  repo: string;
  grade: string | null;
  files: number;
  tokens: number;
  count: number;
  consensus: number;
  verified: number | null;
  cost: number;
  created_at: string;
  status: string;
  mode: Mode;
};
export type Usage = {
  input_tokens: number;
  cached_tokens: number;
  reasoning_tokens: number;
  output_tokens: number;
};
export type Telemetry = Usage & {
  tokens: number;
  cache_hit: number;
  ttft: number | null;
  verified_pct: number | null;
  snap_tokens: number;
  cost: number;
  cache_warming: boolean;
  passes?: Array<Usage & { stage: string }>;
};
export type Finding = {
  id: string;
  title: string;
  category: string;
  severity: string;
  agreement_count: number;
  detected_by: string[];
  file_path: string;
  start_line: number;
  end_line: number;
  verbatim_excerpt: string;
  related_files: string[];
  description: string;
  attack_or_failure_scenario: string;
  fix_guidance: string;
  fix_diff: string;
  cwe_or_tag: string;
  cross_file_hop_count: number;
  evidence_verified: boolean;
  match: string;
  needs_human_review: boolean;
  composite_risk_score: number;
  is_real_bug: number;
  false_positive_risk: number;
  impact_score: number;
  impact_confidence: number;
  remediation_effort: number;
  fix_urgency: string;
  sources: Record<string, { start: number; code: string }>;
};
export type Run = {
  unjudged_candidates?: Array<
    Pick<
      Finding,
      "title" | "description" | "file_path" | "start_line" | "end_line"
    > & { stage: string }
  >;
  created_at: string;
  progress?: AuditProgress;
  started_at?: string;
  run_id: string;
  mode: Mode;
  showcase?: boolean;
  status: "running" | "completed" | "error";
  error?: string;
  repo?: string;
  byok?: boolean;
  manifest: {
    repo: string;
    commit: string;
    tokens: number;
    files_included: number;
    files_omitted: number;
    total_lines: number;
    truncated_files: string[];
    tree: string[];
    excluded_files: string[];
  };
  executive_summary: string;
  health_grade: string;
  telemetry: Telemetry;
  findings: Finding[];
  rejected_candidates: {
    title: string;
    origin_pass: string;
    reason_rejected: string;
  }[];
  dependency_edges: {
    source_file: string;
    target_file: string;
    relation: string;
    finding_ids: string[];
  }[];
};
export type AuditProgress = {
  status: Run["status"];
  elapsed: number;
  updated: number;
  version: number;
  stages: Record<
    string,
    {
      status: string;
      start: number;
      end?: number;
      detail: string;
      updated: number;
      wait_until?: number;
    }
  >;
  counts: Record<string, number>;
  telemetry?: Telemetry;
  eta: {
    basis: string;
    low?: number;
    high?: number;
    overdue?: boolean;
    finishing?: boolean;
  } | null;
  logs: {
    at: string;
    stage: string;
    message: string;
    elapsed: number;
    seq: number;
  }[];
};
export type Turn = {
  scope?: "full" | "finding";
  elapsed?: number;
  response_id: string;
  parent_response_id: string | null;
  prompt: string;
  answer_markdown: string;
  usage: Usage;
};
