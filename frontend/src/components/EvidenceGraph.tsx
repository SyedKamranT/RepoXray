"use client";
import {
  Background,
  Controls,
  ReactFlow,
  Position,
  MarkerType,
  type Node,
  type Edge,
} from "@xyflow/react";
import dagre from "@dagrejs/dagre";
import { useMemo, useState } from "react";
import { FileCode2, X } from "lucide-react";
import * as Dialog from "@radix-ui/react-dialog";
import { levels } from "@/lib/risk";
import type { Run, Finding } from "@/lib/types";
import CodeDiffViewer from "./CodeDiffViewer";

const PAGE_SIZE = 8;
const modes = [
  "All Edges",
  "Finding Traces Only",
  "Static + Findings",
] as const;

export default function EvidenceGraph({
  run,
  investigate,
  onCompiled,
}: {
  run: Run;
  investigate: (f: Finding) => void;
  onCompiled: () => void;
}) {
  const [mode, setMode] = useState<(typeof modes)[number]>(
    run.findings.length ? "Static + Findings" : "All Edges",
  );
  const [focus, setFocus] = useState(
    () =>
      run.findings.find((f) =>
        run.dependency_edges.some((e) => e.finding_ids.includes(f.id)),
      )?.id ?? "",
  );
  const [page, setPage] = useState(0);
  const [selection, select] = useState<{
    path: string;
    ids: string[];
    index: number;
  }>();
  const { nodes, edges, index, pages, count } = useMemo(() => {
    const g = new dagre.graphlib.Graph()
      .setGraph({
        rankdir: "LR",
        nodesep: 34,
        ranksep: 120,
        ranker: "longest-path",
      })
      .setDefaultEdgeLabel(() => ({}));
    const index = new Map<string, Set<string>>();
    const link = (p: string, id: string) => {
      if (!index.has(p)) index.set(p, new Set());
      index.get(p)!.add(id);
    };
    const visible = run.findings.filter((f) => !focus || f.id === focus);
    const anchors = new Set(
      visible.flatMap((f) => [f.file_path, ...f.related_files]),
    );
    const traces = run.dependency_edges.filter(
      (e) =>
        e.edge_source !== "static_import" &&
        (!focus || e.finding_ids.includes(focus)),
    );
    const imports = run.dependency_edges.filter(
      (e) =>
        e.edge_source === "static_import" &&
        (mode === "All Edges" ||
          (mode === "Static + Findings" &&
            (anchors.has(e.source_file) || anchors.has(e.target_file)))),
    );
    // Keep a sample of both edge types visible before paging through large fan-outs.
    const filtered = [
      ...traces.slice(0, 4),
      ...imports.slice(0, 4),
      ...traces.slice(4),
      ...imports.slice(4),
    ];
    const current = filtered.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);
    for (const f of run.findings) {
      if (!current.length && (!focus || focus === f.id))
        link(f.file_path, f.id);
      for (const p of [f.file_path, ...f.related_files])
        if (current.some((e) => e.source_file === p || e.target_file === p))
          link(p, f.id);
    }
    const edges: Edge[] = [];
    for (const e of current) {
      const ids = e.finding_ids.filter((id) =>
        run.findings.some((f) => f.id === id),
      );
      const kind = e.edge_source ?? "finding_trace";
      const severity = levels.find((l) =>
        run.findings.some((f) => ids.includes(f.id) && f.severity === l),
      );
      const color =
        kind === "both"
          ? "var(--mint)"
          : kind === "static_import"
            ? "var(--faint)"
            : `var(--${severity ?? "sub"})`;
      for (const p of [e.source_file, e.target_file])
        if (!index.has(p)) index.set(p, new Set());
      ids.forEach((id) => {
        link(e.source_file, id);
        link(e.target_file, id);
      });
      edges.push({
        id: `e${edges.length}`,
        source: e.source_file,
        target: e.target_file,
        data: { ids },
        className: `edge-${kind}`,
        ariaLabel: `${kind}: ${e.source_file} to ${e.target_file}`,
        animated: kind === "both",
        label:
          kind === "static_import"
            ? undefined
            : e.relation.length > 20
              ? ids.join(", ")
              : e.relation,
        style: {
          stroke: color,
          strokeWidth: kind === "both" ? 3 : kind === "static_import" ? 1.3 : 2,
          strokeDasharray: kind === "static_import" ? "5 5" : undefined,
        },
        labelStyle: { fill: "var(--sub)", fontSize: 11 },
        labelBgStyle: { fill: "var(--surface)" },
        markerEnd: { type: MarkerType.ArrowClosed, color },
      });
    }
    index.forEach((ids, p) =>
      g.setNode(p, { width: 225 + Math.min(6, ids.size) * 12, height: 76 }),
    );
    edges.forEach((e) => g.setEdge(e.source, e.target));
    if (index.size) dagre.layout(g);
    const nodes: Node[] = Array.from(index, ([path, ids]) => {
      const { x, y, width, height } = g.node(path);
      const level = levels.find((l) =>
        run.findings.some((f) => ids.has(f.id) && f.severity === l),
      );
      return {
        id: path,
        position: { x: x - width / 2, y: y - height / 2 },
        sourcePosition: Position.Right,
        targetPosition: Position.Left,
        data: {
          label: (
            <div className="file-node" title={path}>
              <FileCode2 />
              <span>{path}</span>
              <small>
                {ids.size ? `${ids.size} linked / ${level}` : "Import only"}
              </small>
            </div>
          ),
        },
        style: {
          width,
          height,
          borderColor: `var(--${level ?? "rim"})`,
          background: "var(--panel)",
          color: "var(--ink)",
          borderRadius: 10,
        },
      };
    });
    return {
      nodes,
      edges,
      index,
      pages: Math.ceil(filtered.length / PAGE_SIZE),
      count: filtered.length,
    };
  }, [run, mode, page, focus]);
  const linked = run.findings.filter((f) => selection?.ids.includes(f.id));
  const f = linked[selection?.index || 0];
  return (
    <>
      <div className="results-title">
        <h2>Evidence graph</h2>
        <div
          className="graph-controls"
          role="group"
          aria-label="Graph connections"
        >
          {modes.map((m) => (
            <button
              key={m}
              aria-pressed={m === mode}
              onClick={() => {
                setMode(m);
                setFocus("");
                setPage(0);
              }}
            >
              {m}
            </button>
          ))}
        </div>
      </div>
      <div className="graph-key">
        {mode !== "All Edges" && (
          <select
            className="graph-focus"
            value={focus}
            aria-label="Focus graph on finding"
            onChange={(e) => {
              setFocus(e.target.value);
              setPage(0);
            }}
          >
            <option value="">All findings</option>
            {run.findings.map((f) => (
              <option key={f.id} value={f.id}>
                {f.id} · {f.title}
              </option>
            ))}
          </select>
        )}
        <span>
          {count} edges
          {mode === "Static + Findings" ? " around cited files" : ""}
        </span>
        <span>┄ Imports</span>
        <span>━ Traces by severity</span>
        <span className="mint">━━ Both</span>
        {pages > 1 && (
          <>
            <button
              className="btn ml-auto"
              disabled={!page}
              onClick={() => setPage(page - 1)}
            >
              Previous
            </button>
            <select
              className="graph-focus"
              aria-label="Edge page"
              value={page}
              onChange={(e) => setPage(Number(e.target.value))}
            >
              {Array.from({ length: pages }, (_, i) => (
                <option key={i} value={i}>
                  {i + 1} / {pages}
                </option>
              ))}
            </select>
            <button
              className="btn"
              disabled={page + 1 === pages}
              onClick={() => setPage(page + 1)}
            >
              Next
            </button>
          </>
        )}
      </div>
      <div className="graph panel">
        <ReactFlow
          key={`${mode}-${page}-${focus}`}
          nodes={nodes}
          edges={edges}
          fitView
          fitViewOptions={{ maxZoom: 1.15, padding: 0.14 }}
          minZoom={0.025}
          maxZoom={1.8}
          nodesDraggable={false}
          nodesConnectable={false}
          colorMode="dark"
          onNodeClick={(_, n) =>
            select({ path: n.id, ids: [...index.get(n.id)!], index: 0 })
          }
          onEdgeClick={(_, e) =>
            select({
              path:
                e.data?.ids && (e.data.ids as string[]).length
                  ? e.source
                  : `${e.source} → ${e.target}`,
              ids: e.data?.ids as string[],
              index: 0,
            })
          }
        >
          <Background gap={22} color="var(--rim)" />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <Dialog.Root
        open={!!selection}
        onOpenChange={(v) => !v && select(undefined)}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="overlay" />
          <Dialog.Content className="drawer graph-drawer">
            <Dialog.Close className="close" aria-label="Close">
              <X />
            </Dialog.Close>
            <Dialog.Title>Linked findings</Dialog.Title>
            <Dialog.Description>{selection?.path}</Dialog.Description>
            {selection && !f && (
              <p>Static import only. No finding cites this connection.</p>
            )}
            {selection && f && (
              <>
                <select
                  className="field my-5"
                  value={selection.index}
                  onChange={(e) =>
                    select({ ...selection, index: +e.target.value })
                  }
                >
                  {linked.map((x, i) => (
                    <option key={x.id} value={i}>
                      {x.title}
                    </option>
                  ))}
                </select>
                <CodeDiffViewer
                  run={run}
                  onCompiled={onCompiled}
                  key={f.id}
                  f={f}
                  initial={selection.path}
                  investigate={(x) => {
                    select(undefined);
                    investigate(x);
                  }}
                />
              </>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </>
  );
}
