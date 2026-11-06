import { useMemo } from "react";

import type { RfEvent } from "../lib/types";
import { formatClock } from "../lib/format";

interface Call {
  id: string;
  tool: string;
  started?: RfEvent;
  finished?: RfEvent;
  error?: RfEvent;
  detail: string;
}

function isoToMs(ts: string): number {
  const parsed = Date.parse(ts);
  return Number.isNaN(parsed) ? 0 : parsed;
}

export default function ToolCalls({ events }: { events: RfEvent[] }) {
  const calls = useMemo(() => build(events), [events]);

  return (
    <div className="tool-table">
      <div className="tool-table-head">
        <span>工具</span>
        <span>调用</span>
        <span>状态</span>
        <span>耗时</span>
        <span>时间</span>
      </div>
      {calls.length === 0 && <p className="empty">该运行没有工具调用。</p>}
      {calls.map((call) => {
        const status = call.error ? "error" : call.finished ? "ok" : "pending";
        const started = call.started ? isoToMs(call.started.ts) : 0;
        const ended = call.finished ? isoToMs(call.finished.ts) : call.error ? isoToMs(call.error.ts) : 0;
        const duration = started && ended ? ((ended - started) / 1000).toFixed(2) : "—";
        return (
          <div key={call.id} className="tool-table-row">
            <span className="tool-cell-name">{call.tool}</span>
            <span className="tool-cell-detail" title={call.detail}>
              {call.detail || "—"}
            </span>
            <span>
              <span className={`badge ${status === "ok" ? "ok" : status === "error" ? "bad" : "warn"}`}>
                {status === "ok" ? "完成" : status === "error" ? "失败" : "进行中"}
              </span>
            </span>
            <span className="mono">{duration === "—" ? "—" : `${duration}s`}</span>
            <span className="mono">{formatClock(call.started?.ts ?? "")}</span>
          </div>
        );
      })}
    </div>
  );
}

function build(events: RfEvent[]): Call[] {
  const calls = new Map<string, Call>();
  for (const event of events) {
    const id = String(event.payload?.tool_call_id ?? `${event.seq}`);
    if (event.type === "tool.started") {
      const action = event.payload?.action as Record<string, unknown> | undefined;
      const command = action ? String(action.command ?? action.path ?? "") : "";
      const path = action ? String(action.path ?? "") : "";
      calls.set(id, {
        id,
        tool: String(event.payload?.tool_name ?? "tool"),
        started: event,
        detail: [command, path].filter(Boolean).join(" ").slice(0, 120),
      });
      continue;
    }
    if (event.type === "tool.finished" || event.type === "tool.error") {
      const existing = calls.get(id) ?? {
        id,
        tool: String(event.payload?.tool_name ?? "tool"),
        detail: "",
      };
      if (event.type === "tool.finished") existing.finished = event;
      else existing.error = event;
      calls.set(id, existing);
    }
  }
  return [...calls.values()].sort(
    (a, b) => (a.started?.seq ?? 0) - (b.started?.seq ?? 0),
  );
}
