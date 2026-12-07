import { useWorkbench } from "../WorkbenchContext";
import { Icon, type IconName } from "../../lib/icons";
import { PageBody, PageHeader, PageGrid, SectionTitle } from "./Page";
import { DataCard, EmptyState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";

export default function Settings() {
  const { theme, toggleTheme, boot, runs, navigate } = useWorkbench();

  const app = boot?.app;

  return (
    <>
      <PageHeader icon="settings" title="设置" subtitle="外观、工作区与应用信息" />
      <PageBody>
        <PageGrid cols={2}>
          <DataCard title="外观" icon="sun" subtitle="界面主题切换">
            <div className="rf-field-row">
              <Button icon={theme === "dark" ? "moon" : "sun"} onClick={toggleTheme}>
                切换为{theme === "dark" ? "浅色" : "深色"}
              </Button>
              <StatusBadge tone="info" label={theme === "dark" ? "深色主题" : "浅色主题"} dot />
            </div>
            <p className="rf-hint">主题会保存在本地，下次启动时自动恢复。所有页面均按所选主题自动适配。</p>
          </DataCard>

          <DataCard title="应用信息" icon="chip" subtitle="契约与运行时概览">
            {app ? (
              <ul className="rf-kv-list">
                <li><span>模式</span><strong>{app.modeLabel}</strong></li>
                <li><span>契约</span><code>{boot?.contract.schema}</code></li>
                <li><span>版本</span><code>{app.version ?? "—"}</code></li>
                <li><span>Python</span><code>{app.runtime?.pythonVersion ?? "—"}</code></li>
                <li><span>侧车</span><strong>{boot?.sidecar ? boot.sidecar.endpoint : "未连接"}</strong></li>
              </ul>
            ) : (
              <LoadingState label="正在读取应用信息…" />
            )}
          </DataCard>
        </PageGrid>

        <div className="rf-spacer-md" />

        <SectionTitle title="工作区" hint="本地运行与文件存储位置" />
        <PageGrid cols={2}>
          <DataCard title="工作区根" icon="folder" subtitle="运行与项目的根目录">
            {boot ? (
              <ul className="rf-kv-list">
                <li><span>工作区根</span><code>{boot.root}</code></li>
                <li><span>历史存储</span><code>{boot.store.dir}</code></li>
                <li><span>历史状态</span><strong>{boot.store.degraded ? "降级" : "正常"}</strong></li>
                <li><span>运行记录</span><strong>{runs.length} 条</strong></li>
              </ul>
            ) : (
              <EmptyState icon="folder" title="请选择工作区" />
            )}
          </DataCard>

          <DataCard title="快捷入口" icon="list" subtitle="直达常用工作面">
            <div className="rf-quick-grid">
              {[
                { id: "dashboard", icon: "dashboard", label: "总览" },
                { id: "thesis", icon: "thesis", label: "论文" },
                { id: "review", icon: "review", label: "审核" },
                { id: "runtime", icon: "runtime", label: "运行时" },
                { id: "market", icon: "market", label: "扩展" },
                { id: "agent", icon: "agent", label: "智能体" },
              ].map((entry) => (
                <button key={entry.id} className="rf-quick-card" onClick={() => navigate(`/${entry.id}`)}>
                  <span className="rf-quick-icon"><Icon name={entry.icon as IconName} size={18} /></span>
                  <span>{entry.label}</span>
                </button>
              ))}
            </div>
            <p className="rf-hint">提示：侧栏可折叠，使用顶部搜索与主题切换快速操作。</p>
          </DataCard>
        </PageGrid>
      </PageBody>
    </>
  );
}
