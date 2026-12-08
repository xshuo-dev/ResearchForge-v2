import { useEffect, useMemo, useState } from "react";

import type { LiveClient } from "@rf/contracts";
import { useT } from "../lib/i18n";
import { DataCard, EmptyState, ErrorState, StatusBadge } from "./ui/Data";
import { Field, Select } from "./ui/Form";

type DagNode = {
  node_id?: string;
  nodeId?: string;
  id?: string;
  title?: string;
  state?: string;
  status?: string;
  agent?: string;
  depends_on?: string[];
  dependsOn?: string[];
};

type DagRun = {
  dag_id?: string;
  dagId?: string;
  id?: string;
  project_id?: string;
  state?: string;
  title?: string;
  created_at?: string;
};

interface DagGraphProps {
  live: LiveClient;
  projectId?: string;
}

const NODE_W = 190;
const NODE_H = 64;
const GAP_X = 48;
const GAP_Y = 28;

function nodeId(node: DagNode): string {
  return String(node.node_id ?? node.nodeId ?? node.id ?? "");
}

function nodeState(node: DagNode): string {
  return String(node.state ?? node.status ?? "unknown");
}

function dependencyIds(node: DagNode): string[] {
  return (node.depends_on ?? node.dependsOn ?? []).map(String);
}

function layout(nodes: DagNode[]) {
  const byId = new Map(nodes.map((node) => [nodeId(node), node]));
  const depth = new Map<string, number>();
  const resolve = (id: string, seen: Set<string>): number => {
    if (depth.has(id)) return depth.get(id)!;
    if (seen.has(id)) return 0;
    seen.add(id);
    const deps = dependencyIds(byId.get(id) ?? {});
    const value = deps.length ? Math.max(...deps.map((dep) => resolve(dep, seen) + 1)) : 0;
    depth.set(id, value);
    return value;
  };
  nodes.forEach((node) => resolve(nodeId(node), new Set()));
  const levels = new Map<number, DagNode[]>();
  nodes.forEach((node) => {
    const level = depth.get(nodeId(node)) ?? 0;
    levels.set(level, [...(levels.get(level) ?? []), node]);
  });
  const positions = new Map<string, { x: number; y: number }>();
  [...levels.entries()].sort((a, b) => a[0] - b[0]).forEach(([level, levelNodes]) => {
    levelNodes.forEach((node, index) => {
      positions.set(nodeId(node), {
        x: level * (NODE_W + GAP_X),
        y: index * (NODE_H + GAP_Y),
      });
    });
  });
  const width = Math.max(1, levels.size) * (NODE_W + GAP_X) - GAP_X;
  const height = Math.max(1, ...[...levels.values()].map((list) => list.length)) * (NODE_H + GAP_Y) - GAP_Y;
  return { positions, width: Math.max(width, NODE_W), height: Math.max(height, NODE_H) };
}

export default function DagGraph({ live, projectId }: DagGraphProps) {
  const t = useT();
  const [runs, setRuns] = useState<DagRun[]>([]);
  const [selected, setSelected] = useState("");
  const [nodes, setNodes] = useState<DagNode[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const payload = await live.listDagRuns(projectId);
        if (!active) return;
        const list = (payload.runs ?? []) as DagRun[];
        setRuns(list);
        setSelected((current) => current && list.some((run) => String(run.dag_id ?? run.dagId ?? run.id ?? "") === current)
          ? current
          : String(list[0]?.dag_id ?? list[0]?.dagId ?? list[0]?.id ?? ""));
      } catch (cause) {
        if (active) setError(live.errorMessage(cause));
      }
    };
    void load();
    return () => { active = false; };
  }, [live, projectId]);

  useEffect(() => {
    let active = true;
    if (!selected) {
      setNodes([]);
      return;
    }
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const payload = await live.getDagRun(selected);
        if (active) setNodes(payload.nodes as DagNode[]);
      } catch (cause) {
        if (active) setError(live.errorMessage(cause));
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    return () => { active = false; };
  }, [live, selected]);

  const graph = useMemo(() => layout(nodes), [nodes]);
  const positionOf = (id: string) => graph.positions.get(id);

  return (
    <DataCard title={t("wf.title")} icon="workflow" subtitle="DAG dependency graph (live run data)">
      <Field label="DAG run">
        <Select value={selected} onChange={(event) => setSelected(event.target.value)} options={runs.map((run) => ({
          value: String(run.dag_id ?? run.dagId ?? run.id ?? ""),
          label: `${run.title || "DAG"} | ${run.state || "unknown"} | ${run.created_at || ""}`,
        }))} />
      </Field>
      {error ? <ErrorState message={error} onRetry={() => void live.listDagRuns(projectId)} /> : null}
      {!error && !loading && nodes.length === 0 ? (
        <EmptyState icon="workflow" title="No DAG nodes" message="Create and run a DAG to see real nodes and dependencies here." />
      ) : null}
      {!error && nodes.length > 0 ? (
        <div className="rf-dag-graph" style={{ width: graph.width, height: graph.height }}>
          <svg className="rf-dag-edges" width={graph.width} height={graph.height} aria-hidden="true">
            {nodes.flatMap((node) => dependencyIds(node).map((dep) => {
              const from = positionOf(dep);
              const to = positionOf(nodeId(node));
              if (!from || !to) return null;
              return (
                <line
                  key={`${dep}-${nodeId(node)}`}
                  x1={from.x + NODE_W}
                  y1={from.y + NODE_H / 2}
                  x2={to.x}
                  y2={to.y + NODE_H / 2}
                  className="rf-dag-edge"
                />
              );
            }))}
          </svg>
          {nodes.map((node) => {
            const pos = positionOf(nodeId(node));
            if (!pos) return null;
            const state = nodeState(node);
            const tone = state === "completed" ? "ok" : state === "failed" ? "bad" : state === "running" ? "info" : "mute";
            return (
              <div key={nodeId(node)} className={`rf-dag-node rf-dag-node-${state}`} style={{ left: pos.x, top: pos.y, width: NODE_W, height: NODE_H }}>
                <div className="rf-dag-node-head">
                  <strong>{node.title || nodeId(node)}</strong>
                  <StatusBadge tone={tone} label={state} dot />
                </div>
                <span>{node.agent || "research agent"}</span>
              </div>
            );
          })}
        </div>
      ) : null}
    </DataCard>
  );
}
