import type { RfEvent } from "../lib/types";
import { useT } from "../lib/i18n";

/** Raw JSONL view: exactly what `execution.log` contains, one record per row. */
export default function RawLog({ events }: { events: RfEvent[] }) {
  const t = useT();
  return (
    <div className="rawlog">
      <div className="rawlog-head">
        <span>execution.log</span>
        <span className="mono">{t("rl.lines", { n: events.length })}</span>
      </div>
      <div className="rawlog-body">
        {events.map((event) => (
          <div key={event.seq} className="rawlog-line">
            <span className="rawlog-lineno">{String(event.seq).padStart(2, "0")}</span>
            <code className="rawlog-code">{JSON.stringify(event)}</code>
          </div>
        ))}
        {events.length === 0 && <p className="empty">{t("rl.empty")}</p>}
      </div>
    </div>
  );
}
