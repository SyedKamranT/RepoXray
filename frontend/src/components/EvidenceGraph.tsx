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

export default function EvidenceGraph({
  run,
  investigate,
}: {
  run: Run;
  investigate: (f: Finding) => void;
}) {
  const [selection, select] = useState<{
    path: string;
    ids: string[];
    index: number;
  }>();
  const { nodes, edges, index } = useMemo(() => {
    const g = new dagre.graphlib.Graph()
      .setGraph({ rankdir: "LR", nodesep: 34, ranksep: 120 })
      .setDefaultEdgeLabel(() => ({}));
    const index = new Map<string, Set<string>>();
    const link = (p: string, id: string) => {
      if (!index.has(p)) index.set(p, new Set());
      index.get(p)!.add(id);
    };
    for (const f of run.findings)
      for (const p of [f.file_path, ...f.related_files]) link(p, f.id);
    const edges: Edge[] = [];
    for (const e of run.dependency_edges) {
      const ids = e.finding_ids.filter((id) =>
        run.findings.some((f) => f.id === id),
      );
      if (!ids.length) continue;
      ids.forEach((id) => {
        link(e.source_file, id);
        link(e.target_file, id);
      });
      edges.push({
        id: `e${edges.length}`,
        source: e.source_file,
        target: e.target_file,
        data: { ids },
        label: e.relation,
        style: { stroke: "var(--mint)" },
        labelStyle: { fill: "var(--sub)", fontSize: 11 },
        labelBgStyle: { fill: "var(--surface)" },
        markerEnd: { type: MarkerType.ArrowClosed, color: "var(--mint)" },
      });
    }
    index.forEach((ids, p) =>
      g.setNode(p, { width: 225 + Math.min(6, ids.size) * 12, height: 76 }),
    );
    edges.forEach((e) => g.setEdge(e.source, e.target));
    dagre.layout(g);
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
                {ids.size} linked / {level}
              </small>
            </div>
          ),
        },
        style: {
          width,
          height,
          borderColor: `var(--${level})`,
          background: "var(--panel)",
          color: "var(--ink)",
          borderRadius: 10,
        },
      };
    });
    return { nodes, edges, index };
  }, [run]);
  const linked = run.findings.filter((f) => selection?.ids.includes(f.id));
  const f = linked[selection?.index || 0];
  return (
    <>
      <div className="results-title">
        <h2>Evidence graph</h2>
        <p>Select a file or connection to inspect evidence.</p>
      </div>
      <div className="graph panel">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          fitView
          minZoom={0.1}
          maxZoom={1.8}
          nodesDraggable={false}
          nodesConnectable={false}
          colorMode="dark"
          onNodeClick={(_, n) =>
            select({ path: n.id, ids: [...index.get(n.id)!], index: 0 })
          }
          onEdgeClick={(_, e) =>
            select({ path: e.source, ids: e.data?.ids as string[], index: 0 })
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
