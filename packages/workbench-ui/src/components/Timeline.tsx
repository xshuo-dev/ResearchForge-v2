import { useState } from "react";

import type { RfEvent } from "../lib/types";
import { eventTone, formatClock } from "../lib/format";
import { useT } from "../lib/i18n";

export default function Timeline({ events }: { events: RfEvent[] }) {
  const t = useT();
  const [openSeq, setOpenSeq] = useState<number | null>(null);

  return (
    <div className="timeline">
      <div className="timeline-head">
        <span>seq</span>
        <span>{t("tl.type")}</span>
        <span>{t("tl.raw")}</span>
        <span>{t("tl.time")}</span>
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
      {events.length === 0 && <p className="empty">{t("tl.noEvents")}</p>}
    </div>
  );
}
