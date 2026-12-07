/**
 * Research Capability Center (P4).
 *
 * Lists the capabilities the registry declares, shows the full declaration for each
 * (schema, provider, execution mode, timeout, retry, permission, cost, validation rules)
 * and executes a capability against the real backend. The form fields are derived from
 * each capability's own `inputSchema`, so the page never hard-codes a capability's shape
 * and the UI cannot show a capability that the sidecar does not actually offer.
 */
import { useMemo, useState } from "react";

import type { ResearchCapability, ResearchCapabilityList } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, LiveGuard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input } from "../ui/Form";

const MODE_TONE: Record<string, "ok" | "accent" | "warn"> = {
  deterministic: "ok",
  network: "warn",
  model: "accent",
  sandboxed: "ok",
};

const EXECUTION_LABEL: Record<string, string> = {
  deterministic: "确定性",
  network: "网络",
  model: "模型",
  sandboxed: "沙箱",
};

/** A capability's required inputs become one form control, in declaration order. */
function inputsFor(capability: ResearchCapability): string[] {
  const required = capability.inputSchema?.required;
  return Array.isArray(required) ? (required as string[]) : [];
}

export default function Capabilities() {
  const { live, notify } = useWorkbench();
  const listing = useAsync<ResearchCapabilityList>(
    () => (live ? live.listCapabilities() : Promise.resolve<ResearchCapabilityList>({ capabilities: [], count: 0 })),
    [Boolean(live)],
  );
  const [selectedId, setSelectedId] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const capabilities = useMemo(() => listing.data?.capabilities ?? [], [listing.data]);
  const selected = useMemo(
    () => capabilities.find((item) => item.capabilityId === selectedId) ?? null,
    [capabilities, selectedId],
  );

  const selectCapability = (id: string) => {
    setSelectedId(id);
    setResult("");
    setError(null);
    setValues({});
  };

  const run = async () => {
    if (!live || !selected) return;
    setRunning(true);
    setError(null);
    try {
      const payload: Record<string, unknown> = {};
      for (const key of inputsFor(selected)) {
        payload[key] = values[key] ?? "";
      }
      const out = await live.executeCapability(selected.capabilityId, payload);
      setResult(JSON.stringify(out.result, null, 2));
      notify({ tone: "ok", title: "已执行", message: selected.capabilityId });
    } catch (cause) {
      setError(live.errorMessage(cause));
      setResult("");
      notify({ tone: "bad", title: "执行失败", message: live.errorMessage(cause) });
    } finally {
      setRunning(false);
    }
  };

  return (
    <>
      <PageHeader icon="shield" title="科研能力中心" subtitle="统一注册、声明并执行所有科研能力" />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="科研能力由本机侧车进程注册与执行，当前宿主没有可用运行时。" />
        {listing.error ? (
          <ErrorState message={listing.error} onRetry={() => listing.reload()} />
        ) : listing.loading ? (
          <LoadingState />
        ) : capabilities.length === 0 ? (
              <EmptyState title="暂无已注册能力" message="启动本机运行时后，这里会列出全部科研能力。" />
        ) : (
          <div className="rf-grid-2">
            <DataCard title="已注册能力" icon="grid" subtitle={`${capabilities.length} 项能力由统一注册中心管理`}>
              {capabilities.map((capability) => (
                <button
                  key={capability.capabilityId}
                  type="button"
                  className={`rf-cap-item ${selectedId === capability.capabilityId ? "is-selected" : ""}`}
                  onClick={() => selectCapability(capability.capabilityId)}
                >
                  <span className="rf-cap-name">{capability.capabilityName}</span>
                  <span className="rf-cap-id">{capability.capabilityId}</span>
                  <StatusBadge
                    tone={MODE_TONE[capability.executionMode] ?? "accent"}
                    label={EXECUTION_LABEL[capability.executionMode] ?? capability.executionMode}
                  />
                </button>
              ))}
            </DataCard>

            <DataCard title="能力声明" icon="shield" subtitle="输入、提供方、权限与成本策略">
              {selected ? (
                <>
                  <div className="rf-cap-head">
                    <strong>{selected.capabilityName}</strong>
                    <span className="rf-muted">{selected.capabilityId}</span>
                  </div>
                  <p className="rf-cap-desc">{selected.description}</p>
                  <div className="rf-meta-grid">
                    <div><span className="rf-meta-label">提供方</span><span className="rf-meta-value">{selected.provider}</span></div>
                    <div><span className="rf-meta-label">执行模式</span><span className="rf-meta-value">{EXECUTION_LABEL[selected.executionMode] ?? selected.executionMode}</span></div>
                    <div><span className="rf-meta-label">超时</span><span className="rf-meta-value">{selected.timeout}s</span></div>
                    <div><span className="rf-meta-label">权限</span><span className="rf-meta-value">{selected.permission}</span></div>
                    <div><span className="rf-meta-label">重试</span><span className="rf-meta-value">{String(selected.retryPolicy.max_attempts ?? "1")} 次</span></div>
                    <div><span className="rf-meta-label">成本</span><span className="rf-meta-value">{String(selected.costPolicy.cost_type ?? "—")}</span></div>
                  </div>
                  {selected.validationRules.length > 0 && (
                    <SectionTitle title="校验规则" hint="注册中心在执行前强制检查" />
                  )}
                  {selected.validationRules.map((rule) => (
                    <div key={rule} className="rf-rule">{rule}</div>
                  ))}
                </>
              ) : (
                <EmptyState title="请选择一项能力" message="查看它完整的输入输出声明与校验规则。" />
              )}
            </DataCard>

            <DataCard title="执行能力" icon="play" subtitle="参数来自该能力的真实输入 Schema">
              {selected ? (
                <>
                  {inputsFor(selected).map((key) => (
                    <Field key={key} label={key} required>
                      <Input
                        value={values[key] ?? ""}
                        onChange={(event) => setValues((prev) => ({ ...prev, [key]: event.target.value }))}
                        placeholder={`输入 ${key}`}
                      />
                    </Field>
                  ))}
                  <Button icon="play" variant="primary" onClick={() => void run()} loading={running} disabled={running}>
                    执行 {selected.capabilityName}
                  </Button>
                </>
              ) : (
                <EmptyState title="请选择一项能力" message="从左侧选择一项科研能力。" />
              )}
            </DataCard>

            <DataCard title="执行结果" icon="chart" subtitle="后端真实返回，不做任何模拟">
              {error ? <ErrorState message={error} /> : result ? (
                <pre className="rf-cap-result">{result}</pre>
              ) : (
                <EmptyState title="暂无执行记录" message="执行一项能力后，这里显示后端的真实返回。" />
              )}
            </DataCard>
          </div>
        )}
      </PageBody>
    </>
  );
}
