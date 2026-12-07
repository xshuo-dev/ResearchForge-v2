import { useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import type { ProviderStatus, ProviderTestResult, RuntimeInfo } from "../../../../contracts/ts/index";
import { PageBody, PageHeader, PageGrid, StatCard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";

const PROVIDER_OPTIONS = [
  { value: "deepseek", label: "DeepSeek" },
  { value: "openai", label: "OpenAI" },
  { value: "openai-compatible", label: "OpenAI Compatible" },
  { value: "qwen", label: "Qwen (DashScope)" },
  { value: "glm", label: "GLM (Zhipu)" },
  { value: "anthropic", label: "Anthropic Claude" },
  { value: "gemini", label: "Google Gemini" },
];

const DEFAULT_BASE_URLS: Record<string, string> = {
  deepseek: "https://api.deepseek.com",
  openai: "https://api.openai.com/v1",
  "openai-compatible": "",
  qwen: "https://dashscope.aliyuncs.com/compatible-mode/v1",
  glm: "https://open.bigmodel.cn/api/paas/v4",
  anthropic: "https://api.anthropic.com",
  gemini: "https://generativelanguage.googleapis.com/v1beta",
};

const DEFAULT_MODELS: Record<string, string> = {
  deepseek: "deepseek-chat",
  openai: "gpt-4o-mini",
  "openai-compatible": "",
  qwen: "qwen-plus",
  glm: "glm-4-flash",
  anthropic: "claude-3-5-sonnet-latest",
  gemini: "gemini-1.5-flash",
};

type ProviderApi = {
  getProviderStatus: () => Promise<ProviderStatus>;
  setProviderConfig: (request: { provider: string; baseUrl: string; model: string; apiKey: string }) => Promise<ProviderStatus>;
  testProviderConnection: () => Promise<ProviderTestResult>;
};

export default function Models() {
  const { live, client, navigate, notify } = useWorkbench();

  const runtime = useAsync(
    () => (live?.runtimeInfo ? live.runtimeInfo() : client.runtimeInfo ? client.runtimeInfo() : Promise.resolve<RuntimeInfo | null>(null)),
    [Boolean(live?.runtimeInfo), Boolean(client.runtimeInfo)],
  );

  const info = runtime.data ?? null;

  const providerFn = <K extends keyof ProviderApi>(name: K): ProviderApi[K] | undefined => {
    const host = (live ?? client) as Partial<ProviderApi> | null | undefined;
    const candidate = host?.[name];
    return typeof candidate === "function" ? candidate : undefined;
  };

  const providerStatus = useAsync(
    () => {
      const fn = providerFn("getProviderStatus");
      if (!fn) return Promise.resolve<ProviderStatus | null>(null);
      return Promise.resolve(fn() as Promise<ProviderStatus>);
    },
    [Boolean(live?.getProviderStatus), Boolean(client?.getProviderStatus)],
  );

  const [provider, setProvider] = useState("deepseek");
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<ProviderTestResult | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const status = providerStatus.data ?? null;

  const onProviderChange = (value: string) => {
    setProvider(value);
    setBaseUrl(DEFAULT_BASE_URLS[value] ?? "");
    setModel(DEFAULT_MODELS[value] ?? "");
    setFormError(null);
    setTestResult(null);
  };

  const handleSave = async () => {
    const fn = providerFn("setProviderConfig");
    if (!fn) {
      setFormError("当前宿主未提供 Provider 配置入口。");
      return;
    }
    setSaving(true);
    setFormError(null);
    try {
      const next = await (fn as (req: { provider: string; baseUrl: string; model: string; apiKey: string }) => Promise<ProviderStatus>)({
        provider,
        baseUrl,
        model,
        apiKey,
      });
      setApiKey("");
      await providerStatus.reload();
      notify({ tone: "ok", title: "Provider 配置已保存", message: `${next.provider} · ${next.model}` });
    } catch (cause) {
      setFormError(client.errorMessage(cause));
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    const fn = providerFn("testProviderConnection");
    if (!fn) {
      setFormError("当前宿主未提供连接测试入口。");
      return;
    }
    setTesting(true);
    setFormError(null);
    setTestResult(null);
    try {
      const result = (await fn()) as ProviderTestResult;
      setTestResult(result);
      if (result.ok) {
        notify({ tone: "ok", title: "连接测试成功", message: `${result.elapsedSeconds}s · ${result.reply ?? "ok"}` });
      } else {
        notify({ tone: "bad", title: "连接测试失败", message: result.error ?? "未知错误" });
      }
    } catch (cause) {
      setFormError(client.errorMessage(cause));
    } finally {
      setTesting(false);
    }
  };

  return (
    <>
      <PageHeader icon="model" title="模型中心" subtitle="多模型 Provider 配置与运行时诊断" />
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
            value={status ? (status.keyPresent ? "已配置" : "未配置") : "未检测到"}
            hint="仅显示存在性，不暴露密钥内容"
            icon="key"
            tone={status ? (status.keyPresent ? "ok" : "mute") : "mute"}
          />
        </PageGrid>

        <div className="rf-spacer-md" />

        <SectionTitle title="Provider 配置" hint="密钥经 DPAPI 加密后保存在侧车状态库，不会明文存储或回显" />
        <DataCard title="模型接入" icon="model" subtitle="选择提供方并配置 Base URL、模型 ID 与 API Key">
          <div className="rf-form-grid">
            <Field label="提供方" required>
              <Select value={provider} onChange={(event) => onProviderChange(event.target.value)} options={PROVIDER_OPTIONS} />
            </Field>
            <Field label="Base URL" hint="可使用自定义兼容端点">
              <Input icon="link" value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://..." />
            </Field>
            <Field label="模型 ID" required>
              <Input icon="model" value={model} onChange={(event) => setModel(event.target.value)} placeholder="如 deepseek-chat" />
            </Field>
            <Field label="API Key" hint="密码输入，保存后不回显">
              <Input icon="key" type="password" value={apiKey} onChange={(event) => setApiKey(event.target.value)} placeholder="sk-..." autoComplete="off" />
            </Field>
          </div>

          {status ? (
            <ul className="rf-kv-list">
              <li><span>当前提供方</span><strong>{status.provider}</strong></li>
              <li><span>Base URL</span><code>{status.baseUrl}</code></li>
              <li><span>模型</span><code>{status.model}</code></li>
              <li><span>密钥来源</span><code>{status.keySource}</code></li>
              <li><span>密钥状态</span>
                <StatusBadge tone={status.keyPresent ? "ok" : "mute"} label={status.keyPresent ? `已加载 · 前缀 ${status.keyPrefix}` : "未加载"} />
              </li>
            </ul>
          ) : (
            <EmptyState icon="key" title="尚未读取 Provider 状态" message="保存配置或连接侧车后自动读取。" />
          )}

          {formError ? <p className="rf-form-error">{formError}</p> : null}

          {testResult ? (
            <div className={`rf-test-result ${testResult.ok ? "is-ok" : "is-bad"}`}>
              <strong>{testResult.ok ? "连接成功" : "连接失败"}</strong>
              {testResult.elapsedSeconds !== undefined ? <span>耗时 {testResult.elapsedSeconds}s</span> : null}
              {testResult.reply ? <code>{testResult.reply}</code> : null}
              {testResult.error ? <span className="rf-tone-bad">{testResult.error}</span> : null}
            </div>
          ) : null}

          <div className="rf-card-foot">
            <Button size="sm" icon="save" variant="primary" disabled={saving} onClick={() => void handleSave()}>
              {saving ? "保存中…" : "保存配置"}
            </Button>
            <Button size="sm" icon="check" disabled={testing} onClick={() => void handleTest()}>
              {testing ? "测试中…" : "连接测试"}
            </Button>
          </div>
        </DataCard>

        <div className="rf-spacer-md" />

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
            <EmptyState icon="runtime" title="该宿主不提供诊断接口" message="此宿主未提供运行时信息。" />
          )}
          <div className="rf-card-foot">
            <Button size="sm" icon="runtime" onClick={() => navigate("/runtime")}>打开运行时</Button>
          </div>
        </DataCard>
      </PageBody>
    </>
  );
}
