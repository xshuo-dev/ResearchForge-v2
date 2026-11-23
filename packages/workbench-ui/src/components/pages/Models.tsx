import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import type { RuntimeInfo } from "../../../../contracts/ts/index";
import { PageBody, PageHeader, PageGrid, StatCard, DevStatus, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState } from "../ui/Data";
import { Button } from "../ui/Button";

export default function Models() {
  const { live, client, navigate } = useWorkbench();

  const runtime = useAsync(
    () => (live?.runtimeInfo ? live.runtimeInfo() : client.runtimeInfo ? client.runtimeInfo() : Promise.resolve<RuntimeInfo | null>(null)),
    [Boolean(live?.runtimeInfo), Boolean(client.runtimeInfo)],
  );

  const info = runtime.data ?? null;

  return (
    <>
      <PageHeader icon="model" title="模型中心" subtitle="模型与提供方配置、运行时诊断" />
      <PageBody>
        <PageGrid cols={3}>
          <StatCard
            label="运行时模式"
            value={info?.status ?? "—"}
            hint={info?.runtime ? `Python ${info.runtime.pythonVersion}` : "未连接运行时"}
            icon="runtime"
            tone={info?.status === "live" ? "ok" : info?.status === "failed" ? "bad" : "warn"}
          />
          <StatCard
            label="侧车进程"
            value={info?.sidecar ? `PID ${info.sidecar.pid}` : "未连接"}
            hint={info?.sidecar ? info.sidecar.endpoint : "侧车未启动"}
            icon="plug"
            tone={info?.sidecar ? "ok" : "warn"}
          />
          <StatCard
            label="API 密钥"
            value={info?.apiKeyPresent ? "已配置" : "未检测到"}
            hint="仅显示存在性，不暴露密钥内容"
            icon="key"
            tone={info?.apiKeyPresent ? "ok" : "mute"}
          />
        </PageGrid>

        <div style={{ height: 18 }} />

        <DevStatus
          icon="model"
          title="模型提供方配置尚未开放"
          message="当前界面只呈现运行时诊断。模型提供方与推理参数的配置入口将在后续版本接入同一客户端契约。"
          hint="此处不会伪造模型列表或用量，避免误导操作者。"
        />

        <div style={{ height: 18 }} />

        <SectionTitle title="运行时诊断" hint="来自本机侧车的只读诊断信息" />
        <DataCard title="解释器与进程" icon="runtime" subtitle="已解析的 Python 运行时">
          {runtime.loading ? (
            <LoadingState label="读取运行时…" />
          ) : runtime.error ? (
            <ErrorState message={runtime.error} onRetry={runtime.reload} />
          ) : info ? (
            <ul className="rf-kv-list">
              <li><span>状态</span><strong>{info.status}</strong></li>
              <li><span>Python</span><code>{info.runtime?.pythonPath ?? "—"}</code></li>
              <li><span>版本</span><code>{info.runtime?.pythonVersion ?? "—"}</code></li>
              <li><span>工作区根</span><code>{info.workspaceRoot}</code></li>
              <li><span>进程</span><strong>{info.processId}</strong></li>
              {info.error ? <li><span>错误</span><strong className="rf-tone-bad">{info.error}</strong></li> : null}
            </ul>
          ) : (
            <EmptyState icon="runtime" title="该宿主没有诊断接口" message="此宿主未提供运行时信息。" />
          )}
          <div className="rf-card-foot">
            <Button size="sm" icon="runtime" onClick={() => navigate("/runtime")}>打开运行时</Button>
          </div>
        </DataCard>
      </PageBody>
    </>
  );
}
