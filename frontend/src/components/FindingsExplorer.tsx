import { useState } from "react";
import FilterSidebar, { Filters, initial } from "./FilterSidebar";
import FindingCard, { Actions } from "./FindingCard";
import type { Finding } from "@/lib/types";
import { riskOrder, levels } from "@/lib/risk";

export default function FindingsExplorer({
  all,
  ...actions
}: { all: Finding[] } & Actions) {
  const [v, setV] = useState<Filters>(() => {
    const q = new URLSearchParams(window.location.search);
    return {
      q: q.get("q") || "",
      severity: q.getAll("severity"),
      category: q.get("category") || "",
      votes: q.get("votes") || "",
      verified: q.has("verified"),
      review: q.has("review"),
      min: Number(q.get("min")) || 0,
    };
  });
  const [order, setOrder] = useState("risk");
  function update(next: Filters) {
    const u = new URL(location.href);
    Object.entries(next).forEach(([k, val]) => {
      u.searchParams.delete(k);
      if (Array.isArray(val)) val.forEach((x) => u.searchParams.append(k, x));
      else if (val) u.searchParams.set(k, String(val));
    });
    window.history.replaceState(null, "", u);
    setV(next);
  }
  const matches = all.filter(
    (f) =>
      (!v.severity.length || v.severity.includes(f.severity)) &&
      (!v.category || v.category === f.category) &&
      (!v.votes || f.agreement_count === +v.votes) &&
      (!v.review || f.needs_human_review) &&
      (!v.verified || f.evidence_verified) &&
      f.is_real_bug * 100 >= v.min &&
      [f.title, f.description, f.file_path, f.cwe_or_tag, ...f.related_files]
        .join(" ")
        .toLowerCase()
        .includes(v.q.trim().toLowerCase()),
  );
  matches.sort(
    order === "risk"
      ? riskOrder
      : order === "confidence"
        ? (a, b) => b.is_real_bug - a.is_real_bug
        : (a, b) => levels.indexOf(a.severity) - levels.indexOf(b.severity),
  );
  return (
    <div className="explorer">
      <FilterSidebar all={all} value={v} set={update} />
      <div className="min-w-0">
        <div className="results-title">
          <h2>
            {matches.length} {matches.length === 1 ? "finding" : "findings"}
          </h2>
          <label>
            Sort by{" "}
            <select value={order} onChange={(e) => setOrder(e.target.value)}>
              <option value="risk">Highest risk</option>
              <option value="confidence">Bug probability</option>
              <option value="severity">Severity</option>
            </select>
          </label>
        </div>
        {!matches.length && (
          <div className="empty">
            {all.length ? (
              <>
                No matching findings.
                <button className="btn" onClick={() => update(initial)}>
                  Clear filters
                </button>
              </>
            ) : (
              "No findings survived the consensus review."
            )}
          </div>
        )}
        {matches.map((f) => (
          <FindingCard key={f.id} f={f} {...actions} />
        ))}
      </div>
    </div>
  );
}
