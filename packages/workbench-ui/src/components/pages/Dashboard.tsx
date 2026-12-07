import { useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { Icon, type IconName } from "../../lib/icons";
import { formatBytes, relativeTime, stateLabel, stateTone } from "../../lib/format";
import { PageBody, PageHeader, PageGrid, StatCard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, Skeleton, StatusBadge, Table, type BadgeTone, type TableColumn } from "../ui/Data";
import { Button } from "../ui/Button";

export default function Dashboard() {
  const { client, live, boot, runs, navigate, notify } = useWorkbench();
  const [refreshing, setRefreshing] = useState(false);

  const projects = useAsync(
    () => (live ? live.listProjects() : Promise.resolve([])),
    [Boolean(live)],
  );

  const totalEvents = runs.reduce((sum, run) => sum + run.records, 0);
  const running = runs.filter((run) => run.state === "running").length;
  const failed = runs.filter((run) => run.state === "failed").length;

  const columns: TableColumn<(typeof runs)[number]>[] = [
    {
      key: "id",
      label: "运行",
      render: (row) => (
        <button className="rf-link-strong" onClick={() => navigate(`/workflows?run=${row.id}`)}>
          {row.id}
        </button>
      ),
    },
    {
      key: "state",
      label: "状态",
      render: (row) => <StatusBadge tone={stateTone(row.state) as BadgeTone} label={stateLabel(row.state)} dot />,
    },
    { key: "records", label: "事件", align: "right", render: (row) => row.records },
    { key: "bytes", label: "体积", align: "right", render: (row) => formatBytes(row.bytes) },
    { key: "modified", label: "更新", render: (row) => relativeTime(row.modified_ms) },
  ];

  return (
    <>
      <PageHeader
        icon="dashboard"
        title="总览"
        subtitle="ResearchForge 运行状态、项目与运行时的全局视图"
        actions={
          <Button icon="refresh" onClick={async () => {
            setRefreshing(true);
            try {
              await client.bootstrap();
              await navigate("/dashboard");
            } catch (cause) {
              notify({ tone: "bad", title: "刷新失败", message: client.errorMessage(cause) });
            } finally {
              setRefreshing(false);
            }
          }} loading={refreshing}>
            刷新
          </Button>
        }
      />
      <PageBody>
        {projects.error ? (
          <div className="rf-stack-sm">
            <ErrorState message={client.errorMessage(projects.error)} onRetry={projects.reload} />
          </div>
        ) : null}
        <PageGrid cols={4}>
          <StatCard label="运行记录" value={runs.length} hint={`${running} 个进行中`} icon="activity" tone="accent" />
          <StatCard
            label="执行器"
            value={boot?.app.modeLabel ?? "初始化中"}
            hint={boot?.sidecar ? `侧车端口 :${boot.sidecar.port}` : "未连接"}
            icon="runtime"
            tone={boot?.app.mode === "live" ? "ok" : boot?.app.mode === "failed" ? "bad" : "warn"}
          />
          <StatCard
            label="项目"
            value={projects.loading ? <Skeleton variant="pill" /> : projects.data ? projects.data.length : "—"}
            hint={live ? "本机项目" : "该宿主无本地运行时"}
            icon="projects"
          />
          <StatCard
            label="事件总数"
            value={totalEvents}
            hint={failed ? `${failed} 个失败运行` : "全部完成"}
            icon="list"
            tone={failed ? "warn" : "ok"}
          />
        </PageGrid>

        <div className="rf-spacer-md" />

        <PageGrid cols={2}>
          <DataCard
            title="最近运行"
            subtitle="按本地历史顺序排列"
            icon="activity"
            actions={
              <Button size="sm" icon="list" onClick={() => navigate("/workflows")}>
                查看全部
              </Button>
            }
          >
            {runs.length === 0 ? (
              <EmptyState icon="inbox" title="暂无运行记录" message="在“执行工作流”中启动一次真实任务。" />
            ) : (
              <Table columns={columns} rows={runs.slice(0, 8)} rowKey={(row) => row.id} compact />
            )}
          </DataCard>

          <DataCard title="运行时" subtitle="侧车进程与解释器诊断" icon="runtime">
            {!boot ? (
              <div className="rf-stack-sm">
                <Skeleton variant="title" />
                <LoadingState label="正在读取运行时…" />
              </div>
            ) : (
              <ul className="rf-kv-list">
                <li><span>模式</span><strong>{boot.app.modeLabel}</strong></li>
                <li><span>契约</span><code>{boot.contract.schema}</code></li>
                <li><span>Python</span><code>{boot.app.runtime?.pythonVersion ?? "—"}</code></li>
                <li>
                  <span>侧车</span>
                  <strong>{boot.sidecar ? `${boot.sidecar.endpoint}（PID ${boot.sidecar.pid}）` : "未连接"}</strong>
                </li>
                <li><span>工作区</span><code>{boot.root}</code></li>
              </ul>
            )}
            <div className="rf-card-foot">
              <Button size="sm" icon="runtime" onClick={() => navigate("/runtime")}>
                打开运行时
              </Button>
            </div>
          </DataCard>
        </PageGrid>

        <div className="rf-spacer-md" />

        <SectionTitle title="快捷入口" hint="直达常用工作面" />
        <div className="rf-quick-grid">
          {[
            { id: "thesis", icon: "thesis", label: "论文工作台" },
            { id: "writing", icon: "writing", label: "AI 写作" },
            { id: "literature", icon: "literature", label: "文献" },
            { id: "research", icon: "research", label: "科研任务" },
            { id: "review", icon: "review", label: "审核" },
            { id: "market", icon: "market", label: "扩展中心" },
          ].map((entry) => (
            <button key={entry.id} className="rf-quick-card" onClick={() => navigate(`/${entry.id}`)}>
              <span className="rf-quick-icon"><Icon name={entry.icon as IconName} size={18} /></span>
              <span>{entry.label}</span>
            </button>
          ))}
        </div>
      </PageBody>
    </>
  );
}

