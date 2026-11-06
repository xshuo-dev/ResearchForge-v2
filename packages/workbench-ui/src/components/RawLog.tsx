import type { RfEvent } from "../lib/types";

/** Raw JSONL view: exactly what `execution.log` contains, one record per row. */
export default function RawLog({ events }: { events: RfEvent[] }) {
  return (
    <div className="rawlog">
      <div className="rawlog-head">
        <span>execution.log</span>
        <span className="mono">{events.length} 行 · schema rf.task.event.v1</span>
      </div>
      <div className="rawlog-body">
        {events.map((event) => (
          <div key={event.seq} className="rawlog-line">
            <span className="rawlog-lineno">{String(event.seq).padStart(2, "0")}</span>
            <code className="rawlog-code">{JSON.stringify(event)}</code>
          </div>
        ))}
        {events.length === 0 && <p className="empty">日志为空。</p>}
      </div>
    </div>
  );
}
