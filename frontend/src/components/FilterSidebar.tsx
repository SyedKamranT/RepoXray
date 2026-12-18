import { Search, SlidersHorizontal } from "lucide-react";
import { label, levels } from "@/lib/risk";
import type { Finding } from "@/lib/types";
export type Filters = {
  q: string;
  severity: string[];
  category: string;
  votes: string;
  verified: boolean;
  review: boolean;
  min: number;
};
export const initial: Filters = {
  q: "",
  severity: [],
  category: "",
  votes: "",
  verified: false,
  review: false,
  min: 0,
};
export default function FilterSidebar({
  all,
  value: v,
  set,
}: {
  all: Finding[];
  value: Filters;
  set: (v: Filters) => void;
}) {
  const update = (patch: Partial<Filters>) => set({ ...v, ...patch });
  return (
    <aside className="filters">
      <div className="flex justify-between">
        <h3 className="flex items-center gap-2">
          <SlidersHorizontal />
          Filters
        </h3>
        <button onClick={() => set(initial)}>Reset</button>
      </div>
      <label className="search">
        <Search />
        <input
          placeholder="Search findings"
          aria-label="Search findings"
          value={v.q}
          onChange={(e) => update({ q: e.target.value })}
        />
      </label>
      <fieldset>
        <legend>Severity</legend>
        {levels.map((s) => (
          <button
            className="severity-filter"
            key={s}
            aria-pressed={v.severity.includes(s)}
            onClick={() =>
              update({
                severity: v.severity.includes(s)
                  ? v.severity.filter((x) => x !== s)
                  : [...v.severity, s],
              })
            }
          >
            <i style={{ background: `var(--${s})` }} />
            {label(s)}
            <span className="ml-auto mono">
              {all.filter((f) => f.severity === s).length}
            </span>
          </button>
        ))}
      </fieldset>
      <label>
        Category
        <select
          className="field"
          value={v.category}
          onChange={(e) => update({ category: e.target.value })}
        >
          <option value="">All categories</option>
          {Array.from(new Set(all.map((f) => f.category))).map((c) => (
            <option key={c} value={c}>
              {label(c)}
            </option>
          ))}
        </select>
      </label>
      <fieldset>
        <legend>Consensus</legend>
        <div className="votes">
          {["3", "2", "1"].map((n) => (
            <button
              key={n}
              aria-pressed={v.votes === n}
              onClick={() => update({ votes: v.votes === n ? "" : n })}
            >
              {n}/3
            </button>
          ))}
        </div>
      </fieldset>
      <label className="switch">
        Verified only
        <input
          type="checkbox"
          checked={v.verified}
          onChange={(e) => update({ verified: e.target.checked })}
        />
      </label>
      <label className="switch">
        Needs review
        <input
          type="checkbox"
          checked={v.review}
          onChange={(e) => update({ review: e.target.checked })}
        />
      </label>
      <label>
        Min. bug probability <span className="float-right mono">{v.min}%</span>
        <input
          type="range"
          min={0}
          max={100}
          value={v.min}
          onChange={(e) => update({ min: +e.target.value })}
        />
      </label>
    </aside>
  );
}
