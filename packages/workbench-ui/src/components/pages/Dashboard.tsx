import { useState } from "react";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { Icon, type IconName } from "../../lib/icons";
import { formatBytes, stateTone, useRelativeTime, useStateLabel } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { PageBody, PageHeader, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, Skeleton, StatusBadge, Table, type BadgeTone, type TableColumn } from "../ui/Data";
import { Button } from "../ui/Button";

/**
 * Overview as a workbench, not a KPI wall.
 *
 * The old page stacked four stat cards, then a runs table, then two cards and a
 * six-tile shortcut grid — which duplicated the sidebar. This layout answers the
 * only question the overview is for: "what is happening right now, and what do I
 * pick up next". Numbers collapse into one strip, the next actions sit above the
 * activity feed, and everything that was already reachable from the sidebar moves
 * into the rail instead of competing with the content.
 */
export default function Dashboard() {
  const { client, live, boot, runs, navigate, notify } = useWorkbench();
  const t = useT();
  const stateLabel = useStateLabel();
  const relativeTime = useRelativeTime();
  const [refreshing, setRefreshing] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());

  const projects = useAsync(
    () => (live ? live.listProjects() : Promise.resolve([])),
    [Boolean(live)],
  );

  const totalEvents = runs.reduce((sum, run) => sum + run.records, 0);
  const running = runs.filter((run) => run.state === "running").length;
  const failed = runs.filter((run) => run.state === "failed").length;

  const columns: TableColumn<(typeof runs)[number]>[] = [
    {
      key: "pick",
      label: "",
      width: "36px",
      render: (row) => (
        <input
          type="checkbox"
          className="rf-check"
          aria-label={t("dashboard.bulk.select", { id: row.id })}
          checked={selected.has(row.id)}
          onChange={(event) => {
            setSelected((previous) => {
              const next = new Set(previous);
              if (event.target.checked) next.add(row.id);
              else next.delete(row.id);
              return next;
            });
          }}
        />
      ),
    },
    {
      key: "id",
      label: t("dashboard.table.run"),
      render: (row) => (
        <button className="rf-link-strong" onClick={() => navigate(`/workflows?run=${row.id}`)}>
          {row.id}
        </button>
      ),
    },
    {
      key: "state",
      label: t("dashboard.table.state"),
      render: (row) => <StatusBadge tone={stateTone(row.state) as BadgeTone} label={stateLabel(row.state)} dot />,
    },
    { key: "records", label: t("dashboard.table.events"), align: "right", render: (row) => row.records },
    { key: "bytes", label: t("dashboard.table.size"), align: "right", render: (row) => formatBytes(row.bytes) },
    { key: "modified", label: t("dashboard.table.updated"), render: (row) => relativeTime(row.modified_ms) },
  ];

  const exportSelected = () => {
    const picked = runs.filter((run) => selected.has(run.id));
    if (!picked.length) return;
    const header = ["run", "state", "events", "bytes", "modified_ms"];
    const rows = picked.map((run) => [run.id, run.state, String(run.records), String(run.bytes), String(run.modified_ms)]);
    const csv = [header, ...rows]
      .map((line) => line.map((cell) => (/[",\n]/.test(cell) ? `"${cell.replace(/"/g, '""')}"` : cell)).join(","))
      .join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `researchforge-runs-${picked.length}.csv`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
    // A batch action needs a receipt: the file leaves the page, so the toast is the
    // only confirmation the operator sees.
    notify({
      tone: "ok",
      title: t("dashboard.bulk.exported", { n: picked.length }),
      message: t("dashboard.bulk.exportedDetail"),
    });
    setSelected(new Set());
  };

  const focus = [
    { id: "conversation", icon: "chat" as IconName, label: t("nav.conversation.label"), hint: t("nav.conversation.desc") },
    { id: "research", icon: "research" as IconName, label: t("dashboard.shortcuts.research"), hint: t("nav.research.desc") },
    { id: "thesis", icon: "thesis" as IconName, label: t("dashboard.shortcuts.thesis"), hint: t("nav.thesis.desc") },
  ];

  const railLinks = [
    { id: "literature", icon: "literature" as IconName, label: t("dashboard.shortcuts.literature") },
    { id: "review", icon: "review" as IconName, label: t("dashboard.shortcuts.review") },
    { id: "writing", icon: "writing" as IconName, label: t("dashboard.shortcuts.writing") },
    { id: "market", icon: "market" as IconName, label: t("dashboard.shortcuts.market") },
  ];

  return (
    <>
      <PageHeader
        icon="dashboard"
        title={t("dashboard.title")}
        subtitle={t("dashboard.subtitle")}
        actions={
          <Button icon="refresh" onClick={async () => {
            setRefreshing(true);
            try {
              await client.bootstrap();
              // A silent success is indistinguishable from a dead button: the replay
              // data never changes, so the user needs the timestamp to see it worked.
              notify({
                tone: "ok",
                title: t("dashboard.refresh.done"),
                message: new Date().toLocaleTimeString(),
              });
              await navigate("/dashboard");
            } catch (cause) {
              notify({ tone: "bad", title: t("dashboard.refresh.failed"), message: client.errorMessage(cause) });
            } finally {
              setRefreshing(false);
            }
          }} loading={refreshing}>
            {t("dashboard.refresh.button")}
          </Button>
        }
      />
      <PageBody>
        {projects.error ? (
          <div className="rf-stack-sm">
            <ErrorState message={client.errorMessage(projects.error)} onRetry={projects.reload} />
          </div>
        ) : null}

        <div className="rf-workbench">
          <section className="rf-workbench-main">
            <div className="rf-kpi-strip">
              <div className="rf-kpi">
                <span className="rf-kpi-label">{t("dashboard.stats.runs")}</span>
                <strong className="rf-kpi-value">{runs.length}</strong>
                <span className="rf-kpi-hint">{running} {t("dashboard.stats.runningSuffix")}</span>
              </div>
              <div className="rf-kpi">
                <span className="rf-kpi-label">{t("dashboard.stats.executor")}</span>
                <strong className="rf-kpi-value rf-kpi-value--text">{boot?.app.modeLabel ?? t("dashboard.stats.initializing")}</strong>
                <span className="rf-kpi-hint">{boot?.sidecar ? `${t("dashboard.stats.sidecarPrefix")} :${boot.sidecar.port}` : t("dashboard.stats.notConnected")}</span>
              </div>
              <div className="rf-kpi">
                <span className="rf-kpi-label">{t("dashboard.stats.projects")}</span>
                <strong className="rf-kpi-value">{projects.loading ? <Skeleton variant="pill" /> : projects.data ? projects.data.length : "—"}</strong>
                <span className="rf-kpi-hint">{live ? t("dashboard.stats.localProjects") : t("dashboard.stats.noLocalRuntime")}</span>
              </div>
              <div className="rf-kpi">
                <span className="rf-kpi-label">{t("dashboard.stats.totalEvents")}</span>
                <strong className="rf-kpi-value">{totalEvents}</strong>
                <span className="rf-kpi-hint">{failed ? `${failed} ${t("dashboard.stats.failedSuffix")}` : t("dashboard.stats.allDone")}</span>
              </div>
            </div>

            <SectionTitle title={t("dashboard.focus.title")} hint={t("dashboard.focus.hint")} />
            <div className="rf-focus-row">
              {focus.map((entry) => (
                <button key={entry.id} type="button" className="rf-focus" onClick={() => navigate(`/${entry.id}`)}>
                  <span className="rf-focus-icon"><Icon name={entry.icon} size={18} /></span>
                  <strong>{entry.label}</strong>
                  <span className="rf-focus-hint">{entry.hint}</span>
                </button>
              ))}
            </div>

            <DataCard
              title={t("dashboard.recentRuns.title")}
              subtitle={t("dashboard.recentRuns.subtitle")}
              icon="activity"
              actions={
                <Button size="sm" icon="list" onClick={() => navigate("/workflows")}>
                  {t("dashboard.recentRuns.viewAll")}
                </Button>
              }
            >
              {selected.size > 0 ? (
                <div className="rf-bulk-bar">
                  <span className="rf-bulk-count">{t("dashboard.bulk.selected", { n: selected.size })}</span>
                  <Button size="sm" icon="save" variant="secondary" onClick={exportSelected}>
                    {t("dashboard.bulk.export")}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
                    {t("dashboard.bulk.clear")}
                  </Button>
                </div>
              ) : null}
              {runs.length === 0 ? (
                <EmptyState icon="inbox" title={t("dashboard.recentRuns.empty.title")} message={t("dashboard.recentRuns.empty.message")} action={{ label: t("dashboard.recentRuns.empty.action"), icon: "play", onClick: () => navigate("/workflows") }} />
              ) : (
                <Table columns={columns} rows={runs.slice(0, 8)} rowKey={(row) => row.id} compact />
              )}
            </DataCard>
          </section>

          <aside className="rf-workbench-rail">
            <DataCard title={t("dashboard.runtime.title")} subtitle={t("dashboard.runtime.subtitle")} icon="runtime">
              {!boot ? (
                <div className="rf-stack-sm">
                  <Skeleton variant="title" />
                  <LoadingState label={t("dashboard.runtime.loading")} />
                </div>
              ) : (
                <ul className="rf-kv-list">
                  <li><span>{t("dashboard.runtime.mode")}</span><strong>{boot.app.modeLabel}</strong></li>
                  <li><span>{t("dashboard.runtime.contract")}</span><code>{boot.contract.schema}</code></li>
                  <li><span>{t("dashboard.runtime.python")}</span><code>{boot.app.runtime?.pythonVersion ?? "—"}</code></li>
                  <li>
                    <span>{t("dashboard.runtime.sidecar")}</span>
                    <strong>{boot.sidecar ? `${boot.sidecar.endpoint}（${t("dashboard.runtime.pidSuffix")} ${boot.sidecar.pid}）` : t("dashboard.stats.notConnected")}</strong>
                  </li>
                  <li><span>{t("dashboard.runtime.workspace")}</span><code>{boot.root}</code></li>
                </ul>
              )}
              <div className="rf-card-foot">
                <Button size="sm" icon="runtime" onClick={() => navigate("/runtime")}>
                  {t("dashboard.runtime.openButton")}
                </Button>
              </div>
            </DataCard>

            <DataCard title={t("dashboard.shortcuts.title")} subtitle={t("dashboard.shortcuts.hint")} icon="spark">
              <ul className="rf-rail-links">
                {railLinks.map((entry) => (
                  <li key={entry.id}>
                    <button type="button" onClick={() => navigate(`/${entry.id}`)}>
                      <Icon name={entry.icon} size={16} />
                      <span>{entry.label}</span>
                      <Icon name="chevronRight" size={14} />
                    </button>
                  </li>
                ))}
              </ul>
            </DataCard>
          </aside>
        </div>
      </PageBody>
    </>
  );
}
