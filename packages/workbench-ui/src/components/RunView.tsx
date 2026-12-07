import type { FileNode, RfEvent, RunInfo } from "../lib/types";
import { formatBytes, formatTime, stateTone, useStateLabel } from "../lib/format";
import { useT, tStatic } from "../lib/i18n";
import { StatusBadge, type BadgeTone } from "./ui/Data";
import { Tabs } from "./ui/Nav";
import Conversation from "./Conversation";
import Inspector from "./Inspector";
import RawLog from "./RawLog";
import Timeline from "./Timeline";
import ToolCalls from "./ToolCalls";

export type TabKey = "conversation" | "timeline" | "tools" | "rawlog";

const TABS: { key: TabKey; labelKey: string; hintKey: string }[] = [
  { key: "conversation", labelKey: "run.tabConversation", hintKey: "run.tabConversationHint" },
  { key: "timeline", labelKey: "run.tabTimeline", hintKey: "run.tabTimelineHint" },
  { key: "tools", labelKey: "run.tabTools", hintKey: "run.tabToolsHint" },
  { key: "rawlog", labelKey: "run.tabRawLog", hintKey: "run.tabRawLogHint" },
];

interface Props {
  run: RunInfo | null;
  events: RfEvent[];
  files: FileNode[];
  tab: TabKey;
  loading: boolean;
  stopping: boolean;
  /** False in replay mode: the stop control must never look armed. */
  liveRuntime: boolean;
  error: string | null;
  onTab: (tab: TabKey) => void;
  onOpenFile: (path: string) => void;
  onStop: () => void;
}

export default function RunView({
  run,
  events,
  files,
  tab,
  loading,
  stopping,
  liveRuntime,
  error,
  onTab,
  onOpenFile,
  onStop,
}: Props) {
  const stateLabel = useStateLabel();
  const t = useT();
  return (
    <div className="main-grid">
      <section className="workbench">
        <header className="run-header">
          <div className="run-title-row">
            <div>
              <div className="crumb">
                <span>{t("run.breadcrumb")}</span>
                <span className="crumb-sep">/</span>
                <span className="crumb-current">{run?.id ?? t("run.noRunSelected")}</span>
              </div>
              <h1>{run ? titleFor(run) : t("run.pickRun")}</h1>
            </div>
            <div className="run-actions">
              <span className="badge warn" title={t("run.replayBadgeTitle")}>
                {t("run.replayBadge")}
              </span>
              <span className="badge mute" title={t("run.executorBadgeTitle")}>
                {t("run.executorBadge")}
              </span>
              <button
                className="stop-header"
                onClick={onStop}
                disabled={!run || stopping || !liveRuntime}
                title={
                  liveRuntime
                    ? t("insp.stopHintLive")
                    : t("insp.stopHintReplay")
                }
              >
                {stopping ? t("insp.stopping") : t("insp.stop")}
              </button>
            </div>
          </div>
          <div className="rf-badge-row">
            {run && (
              <>
                <StatusBadge tone={stateTone(run.state) as BadgeTone} label={stateLabel(run.state)} dot />
                <StatusBadge tone="mute" label={t("run.eventCount", { n: run.records })} />
                <StatusBadge tone="mute" label={formatBytes(run.bytes)} />
                <StatusBadge tone="mute" label={t("run.updatedAt", { time: formatTime(run.modified_ms) })} />
                <StatusBadge tone="mute" label={<code>{run.task_id ?? "no-task-id"}</code>} />
              </>
            )}
          </div>
          <div className="run-tabs">
            <Tabs
              items={TABS.map((item) => ({ id: item.key, label: t(item.labelKey) }))}
              value={tab}
              onChange={(id) => onTab(id as TabKey)}
            />
            {loading && <span className="muted small">{t("run.reading")}</span>}
          </div>
        </header>

        {error && <div className="error-banner">{error}</div>}

        <div className="run-body">
          {tab === "conversation" && <Conversation events={events} onOpenFile={onOpenFile} />}
          {tab === "timeline" && <Timeline events={events} />}
          {tab === "tools" && <ToolCalls events={events} />}
          {tab === "rawlog" && <RawLog events={events} />}
        </div>
      </section>

      <Inspector
        run={run}
        events={events}
        files={files}
        onOpenFile={onOpenFile}
        onStop={onStop}
        stopping={stopping}
        liveRuntime={liveRuntime}
      />
    </div>
  );
}

function titleFor(run: RunInfo): string {
  const has = (name: string) => run.artifacts.some((artifact) => artifact === name);
  if (has("dataset.csv") && has("result.png")) return tStatic("run.titleReproducible");
  if (run.artifacts.length > 0) return tStatic("run.titleArtifacts", { id: run.id, n: run.artifacts.length });
  return run.id;
}
