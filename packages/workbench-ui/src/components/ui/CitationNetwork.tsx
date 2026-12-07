import type { BadgeTone } from "./Data";
import { useT } from "../../lib/i18n";

export interface CitationNode {
  id: string;
  label: string;
  tone?: BadgeTone;
}

export interface CitationEdge {
  from: string;
  to: string;
}

const TONE_COLOR: Record<BadgeTone, string> = {
  ok: "var(--ok)",
  warn: "var(--warn)",
  bad: "var(--bad)",
  info: "var(--info)",
  mute: "var(--mute)",
  accent: "var(--accent)",
};

const SIZE = 300;
const CENTER = SIZE / 2;
const RADIUS = 96;
const NODE_R = 7;

function truncate(label: string, max = 16): string {
  return label.length > max ? `${label.slice(0, max - 1)}…` : label;
}

/**
 * Pure-SVG citation / co-occurrence graph. Nodes sit on a circle (a stable,
 * dependency-free stand-in for a force layout) and edges are straight lines.
 * No layout library is introduced; the visualization stays a schematic.
 */
export function CitationNetwork({ nodes, edges }: { nodes: CitationNode[]; edges: CitationEdge[] }) {
  const positions = new Map<string, { x: number; y: number }>();
  nodes.forEach((node, index) => {
    const angle = nodes.length <= 1 ? 0 : (Math.PI * 2 * index) / (nodes.length - 1) - Math.PI / 2;
    positions.set(node.id, {
      x: CENTER + RADIUS * Math.cos(angle),
      y: CENTER + RADIUS * Math.sin(angle),
    });
  });

  const drawnEdges = edges.filter((edge) => positions.has(edge.from) && positions.has(edge.to));
  const t = useT();

  return (
    <svg className="rf-citation-network" viewBox={`0 0 ${SIZE} ${SIZE}`} role="img" aria-label={t("cn.aria")}>
      {drawnEdges.map((edge, index) => {
        const a = positions.get(edge.from)!;
        const b = positions.get(edge.to)!;
        return (
          <line
            key={`${edge.from}-${edge.to}-${index}`}
            className="rf-citation-edge"
            x1={a.x}
            y1={a.y}
            x2={b.x}
            y2={b.y}
          />
        );
      })}
      {nodes.map((node) => {
        const { x, y } = positions.get(node.id)!;
        const tone = node.tone ?? "mute";
        return (
          <g key={node.id}>
            <circle
              className="rf-citation-node"
              cx={x}
              cy={y}
              r={NODE_R}
              style={{ fill: TONE_COLOR[tone] }}
            />
            <text className="rf-citation-label" x={x} y={y + NODE_R + 12} textAnchor="middle">
              {truncate(node.label)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export default CitationNetwork;
