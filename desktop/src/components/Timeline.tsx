import { useState } from "react";

import type { RfEvent } from "../lib/types";
import { eventTone, formatClock } from "../lib/format";

export default function Timeline({ events }: { events: RfEvent[] }) {
  const [openSeq, setOpenSeq] = useState<number | null>(null);

  return (
    <div className="timeline">
      <div className="timeline-head">
        <span>seq</span>
        <span>事件类型</span>
        <span>原始事件</span>
        <span>时间</span>
      </div>
      {events.map((event) => {
        const open = openSeq === event.seq;
        return (
          <div key={`${event.seq}-${event.type}`} className="timeline-row-wrap">
            <button
              className={`timeline-row ${open ? "is-open" : ""}`}
              onClick={() => setOpenSeq(open ? null : event.seq)}
            >
              <span className="seq">{String(event.seq).padStart(2, "0")}</span>
              <span className={`badge ${eventTone(event.type)}`}>{event.type}</span>
              <span className="raw-type">{event.source?.raw_event_type ?? "—"}</span>
              <span className="raw-time">{formatClock(event.ts)}</span>
            </button>
            {open && (
              <pre className="payload-json">{JSON.stringify(event, null, 2)}</pre>
            )}
          </div>
        );
      })}
      {events.length === 0 && <p className="empty">该运行没有事件记录。</p>}
    </div>
  );
}
