import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import { compact, number, money } from "@/lib/api";
import { levels, label } from "@/lib/risk";
import type { Run } from "@/lib/types";
function Chart({
  title,
  data,
}: {
  title: string;
  data: { name: string; count: number; color: string }[];
}) {
  return (
    <section className="panel chart">
      <h3>{title}</h3>
      <ResponsiveContainer height={195} width="100%">
        <BarChart
          data={data}
          margin={{ top: 18, right: 8, bottom: 0, left: -18 }}
        >
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis
            dataKey="name"
            tickLine={false}
            fontSize={11}
            stroke="var(--muted)"
          />
          <YAxis
            tickFormatter={(n) => compact(n)}
            allowDecimals={false}
            fontSize={11}
            stroke="var(--muted)"
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            cursor={{ fill: "var(--light)" }}
            contentStyle={{
              background: "var(--surface)",
              borderColor: "var(--rim)",
            }}
            itemStyle={{ color: "var(--ink)" }}
          />
          <Bar
            dataKey="count"
            barSize={28}
            radius={[4, 4, 0, 0]}
            isAnimationActive={false}
          >
            {data.map((d) => (
              <Cell key={d.name} fill={d.color} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </section>
  );
}
export default function TelemetryView({ run: r }: { run: Run }) {
  const t = r.telemetry;
  return (
    <div className="analysis">
      <h2>Judge summary</h2>
      <p>{r.executive_summary}</p>
      <div className="charts">
        <Chart
          title="Severity"
          data={levels.map((l) => ({
            name: label(l),
            count: r.findings.filter((f) => f.severity === l).length,
            color: `var(--${l})`,
          }))}
        />
        <Chart
          title="Consensus"
          data={[1, 2, 3].map((n) => ({
            name: `${n}/3`,
            count: r.findings.filter((f) => f.agreement_count === n).length,
            color: ["var(--muted)", "var(--low)", "var(--mint)"][n - 1],
          }))}
        />
        <Chart
          title="Token usage"
          data={[
            {
              name: "Uncached",
              count: t.input_tokens - t.cached_tokens,
              color: "var(--low)",
            },
            { name: "Cached", count: t.cached_tokens, color: "var(--mint)" },
            { name: "Output", count: t.output_tokens, color: "var(--amber)" },
            { name: "Snap", count: t.snap_tokens, color: "var(--muted)" },
          ]}
        />
      </div>
      <h2>Context economics</h2>
      <p>
        Each specialist sees {number(t.tokens)} estimated tokens. A retrieval
        system using ten 1,000-token chunks would show at most{" "}
        {Math.min(100, 1000000 / t.tokens).toFixed(2)}% of this context per
        pass. This comparison is illustrative.
      </p>
      <div className="scroll-table">
        <table>
          <thead>
            <tr>
              {[
                "Pass",
                "Input",
                "Cached",
                "Output",
                "Reasoning",
                "Est. cost",
              ].map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {t.passes?.map((p) => (
              <tr key={p.stage}>
                <td>{label(p.stage)}</td>
                <td>{number(p.input_tokens)}</td>
                <td>{number(p.cached_tokens)}</td>
                <td>{number(p.output_tokens)}</td>
                <td>{number(p.reasoning_tokens)}</td>
                <td>
                  {money(
                    ((p.input_tokens - p.cached_tokens) * 0.1 +
                      p.cached_tokens * 0.01 +
                      p.output_tokens * 0.5) /
                      1e6,
                  )}
                </td>
              </tr>
            ))}
            <tr>
              <td>Snap 1.3</td>
              <td>{number(t.snap_tokens)}</td>
              <td>—</td>
              <td>0</td>
              <td>—</td>
              <td>{money((t.snap_tokens * 0.04) / 1e6)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <h2>Rejected candidates</h2>
      {r.rejected_candidates.length ? (
        <div className="scroll-table">
          <table>
            <thead>
              <tr>
                <th>Candidate</th>
                <th>Specialist</th>
                <th>Judge reasoning</th>
              </tr>
            </thead>
            <tbody>
              {r.rejected_candidates.map((x, i) => (
                <tr key={i}>
                  <td>{x.title}</td>
                  <td>{label(x.origin_pass)}</td>
                  <td>{x.reason_rejected}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>No candidates rejected.</p>
      )}
      <details>
        <summary>
          Snapshot manifest / {r.manifest.files_included} included /{" "}
          {r.manifest.files_omitted} omitted
        </summary>
        {Object.entries({
          Included: r.manifest.tree,
          "Over budget": r.manifest.truncated_files,
          Excluded: r.manifest.excluded_files,
        }).map(([name, paths]) => (
          <div key={name}>
            <h3>{name}</h3>
            <pre>{paths.join("\n") || "None"}</pre>
          </div>
        ))}
      </details>
    </div>
  );
}
