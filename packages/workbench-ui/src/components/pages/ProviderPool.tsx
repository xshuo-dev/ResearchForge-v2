import { useEffect, useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import type {
  LlmProvider, LlmAccount, ProviderRegistry,
} from "../../../../contracts/ts/index";
import { DataCard, EmptyState, LoadingState } from "../ui/Data";
import { Button } from "../ui/Button";
import { Input, Select } from "../ui/Form";

type RegistryApi = {
  providerRequest: (method: string, path: string, body?: unknown) => Promise<unknown>;
};

const PROTOCOLS = [
  { value: "openai", label: "OpenAI 兼容" },
  { value: "responses", label: "OpenAI Responses" },
  { value: "anthropic", label: "Anthropic 兼容" },
  { value: "gemini", label: "Google Gemini" },
  { value: "system-one", label: "System One" },
];

const KNOWN_PROVIDERS = [
  { name: "DeepSeek", baseUrl: "https://api.deepseek.com", protocol: "openai", models: ["deepseek-chat", "deepseek-reasoner"] },
  { name: "OpenAI", baseUrl: "https://api.openai.com/v1", protocol: "openai", models: ["gpt-4o", "gpt-4o-mini"] },
  { name: "Qwen", baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1", protocol: "openai", models: ["qwen-plus", "qwen3.5-27b"] },
  { name: "GLM", baseUrl: "https://open.bigmodel.cn/api/paas/v4", protocol: "openai", models: ["glm-4-flash", "glm-4.6"] },
  { name: "Anthropic", baseUrl: "https://api.anthropic.com", protocol: "anthropic", models: ["claude-3-5-sonnet-latest"] },
  { name: "Gemini", baseUrl: "https://generativelanguage.googleapis.com/v1beta", protocol: "gemini", models: ["gemini-1.5-flash"] },
];

export default function ProviderPool() {
  const { live, client, notify } = useWorkbench();
  const t = useT();
  const host = (live ?? client) as Partial<RegistryApi> | null | undefined;
  const request = typeof host?.providerRequest === "function" ? host.providerRequest : undefined;

  const [registry, setRegistry] = useState<ProviderRegistry | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [selectedProvider, setSelectedProvider] = useState<string>("");
  const [expanded, setExpanded] = useState<string>("");

  // Custom provider form
  const [customName, setCustomName] = useState("");
  const [customBase, setCustomBase] = useState("");
  const [customProtocol, setCustomProtocol] = useState("openai");
  // Account form
  const [accountLabel, setAccountLabel] = useState("");
  const [accountKey, setAccountKey] = useState("");
  const [newModel, setNewModel] = useState("");
  const [testResults, setTestResults] = useState<Record<string, string>>({});

  const reload = async () => {
    if (!request) { setLoading(false); return; }
    setLoading(true); setError(null);
    try {
      const data = (await request("GET", "/v1/providers")) as ProviderRegistry;
      setRegistry(data);
      if (!selectedProvider && data.providers?.length) setSelectedProvider(data.activeProviderId || data.providers[0].id);
    } catch (cause) {
      setError(client.errorMessage(cause));
    } finally { setLoading(false); }
  };

  useEffect(() => { void reload(); }, [request]);

  const call = async (method: string, path: string, body?: unknown) => {
    if (!request) throw new Error(t("models.providerConfigMissing"));
    setBusy(true); setError(null);
    try {
      const result = await request(method, path, body);
      await reload();
      return result;
    } catch (cause) {
      setError(client.errorMessage(cause));
      throw cause;
    } finally { setBusy(false); }
  };

  const addKnown = async (preset: typeof KNOWN_PROVIDERS[number]) => {
    try {
      await call("POST", "/v1/providers", { name: preset.name, baseUrl: preset.baseUrl, protocol: preset.protocol, models: preset.models });
      notify({ tone: "ok", title: "供应商已添加", message: preset.name });
    } catch { /* handled in call */ }
  };

  const addCustom = async () => {
    if (!customName.trim()) return;
    try {
      await call("POST", "/v1/providers", { name: customName, baseUrl: customBase, protocol: customProtocol });
      setCustomName(""); setCustomBase("");
      notify({ tone: "ok", title: "自定义供应商已添加", message: customName });
    } catch { /* handled */ }
  };

  const addAccount = async (providerId: string) => {
    if (!accountKey.trim()) return;
    try {
      await call("POST", `/v1/providers/${providerId}/accounts`, { label: accountLabel || "API key", apiKey: accountKey });
      setAccountLabel(""); setAccountKey("");
      notify({ tone: "ok", title: "账号已添加" });
    } catch { /* handled */ }
  };

  const fetchModels = async (providerId: string) => {
    try {
      const result = (await call("GET", `/v1/providers/${providerId}/models`)) as { fetched?: number; error?: string };
      if (result?.error) notify({ tone: "warn", title: "获取模型失败", message: result.error });
      else notify({ tone: "ok", title: "模型列表已更新", message: `新增 ${result?.fetched ?? 0} 个` });
    } catch { /* handled */ }
  };

  const toggleModel = async (provider: LlmProvider, model: string) => {
    const selected = new Set(provider.selectedModels ?? []);
    if (selected.has(model)) selected.delete(model); else selected.add(model);
    await call("POST", `/v1/providers/${provider.id}/models`, { models: [...selected] });
  };

  const testModel = async (provider: LlmProvider, model: string) => {
    const account = registry?.accounts.find((a) => a.providerId === provider.id && a.id === registry.activeAccountId)
      ?? registry?.accounts.find((a) => a.providerId === provider.id);
    if (!account) { notify({ tone: "warn", title: "请先添加账号密钥" }); return; }
    const key = `${provider.id}:${account.id}:${model}`;
    setTestResults((p) => ({ ...p, [key]: "testing" }));
    try {
      const result = (await request!("POST", `/v1/providers/${provider.id}/accounts/${account.id}/models/${encodeURIComponent(model)}/test`, {})) as { ok: boolean; error?: string; reply?: string };
      setTestResults((p) => ({ ...p, [key]: result.ok ? `✓ ${result.reply ?? "ok"}` : `✗ ${result.error ?? "failed"}` }));
    } catch (cause) { setTestResults((p) => ({ ...p, [key]: `✗ ${client.errorMessage(cause)}` })); }
  };

  const activateAccount = async (account: LlmAccount) => {
    await call("POST", `/v1/providers/${account.providerId}/accounts/${account.id}/activate`, {});
    notify({ tone: "ok", title: "已切换账号", message: account.label });
  };

  const activateProvider = async (p: LlmProvider) => {
    await call("POST", `/v1/providers/${p.id}/activate`, {});
    setSelectedProvider(p.id);
  };

  if (loading) return <DataCard title="供应商池" icon="model"><LoadingState label="加载供应商..." /></DataCard>;

  return (
    <DataCard title="供应商池（Magpie 风格）" icon="model" subtitle="汇集所有订阅与 API Key；额度用完自动轮转下一个账号">
      {error ? <p className="rf-form-error">{error}</p> : null}

      <div className="rf-spacer-sm" />
      <div className="rf-section-label">快速添加已知供应商</div>
      <div className="rf-chip-row">
        {KNOWN_PROVIDERS.map((p) => (
          <button key={p.name} type="button" className="rf-chip" disabled={busy} onClick={() => void addKnown(p)}>+ {p.name}</button>
        ))}
      </div>

      <div className="rf-inline-form">
        <Input value={customName} onChange={(e) => setCustomName(e.target.value)} placeholder="自定义供应商名称" aria-label="供应商名称" />
        <Input value={customBase} onChange={(e) => setCustomBase(e.target.value)} placeholder="https://.../v1" aria-label="Base URL" />
        <Select value={customProtocol} onChange={(e) => setCustomProtocol(e.target.value)} options={PROTOCOLS} aria-label="协议类型" title="协议类型" />
        <Button size="sm" variant="primary" disabled={busy || !customName.trim()} onClick={() => void addCustom()}>添加自定义供应商</Button>
      </div>

      <div className="rf-spacer-md" />
      {!registry?.providers?.length ? (
        <EmptyState icon="model" title="还没有供应商" message="添加一个供应商，再配置账号密钥与模型" />
      ) : registry.providers.map((provider) => {
        const accs = registry.accounts.filter((a) => a.providerId === provider.id);
        const isOpen = expanded === provider.id || selectedProvider === provider.id;
        return (
          <div key={provider.id} className="rf-provider-block">
            <div className="rf-provider-head">
              <button type="button" className="rf-provider-title" onClick={() => setExpanded(isOpen ? "" : provider.id)}>
                {registry.activeProviderId === provider.id ? "● " : ""}{provider.name}
              </button>
              <span className="rf-hint">{provider.protocol} · {provider.baseUrl}</span>
              <div className="rf-provider-actions">
                {registry.activeProviderId !== provider.id ? <Button size="sm" onClick={() => void activateProvider(provider)}>设为当前</Button> : null}
                <Button size="sm" icon="refresh" disabled={busy} onClick={() => void fetchModels(provider.id)}>获取模型</Button>
                <Button size="sm" variant="danger" disabled={busy} onClick={() => void call("DELETE", `/v1/providers/${provider.id}`).catch(() => {})}>移除</Button>
              </div>
            </div>

            {isOpen ? (
              <>
                <div className="rf-section-label">账号（额度用完自动轮转）</div>
                {accs.map((acc) => (
                  <div key={acc.id} className="rf-account-row">
                    <span className="rf-chip is-active">{acc.label} · {acc.keyPrefix}</span>
                    {registry.activeAccountId === acc.id ? <span className="rf-hint">使用中</span> : <Button size="sm" onClick={() => void activateAccount(acc)}>切换</Button>}
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => void call("DELETE", `/v1/providers/${provider.id}/accounts/${acc.id}`).catch(() => {})}>删除</Button>
                  </div>
                ))}
                <div className="rf-inline-form">
                  <Input value={accountLabel} onChange={(e) => setAccountLabel(e.target.value)} placeholder="账号标签（可选）" aria-label="账号标签" />
                  <Input type="password" value={accountKey} onChange={(e) => setAccountKey(e.target.value)} placeholder="粘贴 API 密钥" aria-label="API 密钥" autoComplete="off" />
                  <Button size="sm" disabled={busy || !accountKey.trim()} onClick={() => void addAccount(provider.id)}>添加账号</Button>
                </div>

                <div className="rf-section-label">模型（勾选后供 Agent 使用）</div>
                <div className="rf-chip-row">
                  {(provider.models ?? []).map((model) => {
                    const selected = (provider.selectedModels ?? []).includes(model);
                    const testKey = `${provider.id}:${registry.activeAccountId}:${model}`;
                    return (
                      <span key={model} className={`rf-chip rf-model-chip ${selected ? "is-active" : ""}`}>
                        <button type="button" className="rf-chip-action" onClick={() => void toggleModel(provider, model)}>{selected ? "✓" : "○"}</button>
                        <span>{model}</span>
                        <button type="button" className="rf-chip-action" disabled={busy} onClick={() => void testModel(provider, model)}>⌁</button>
                        {testResults[testKey] ? <span className="rf-model-chip-test">{testResults[testKey]}</span> : null}
                      </span>
                    );
                  })}
                </div>
                <div className="rf-inline-form">
                  <Input value={newModel} onChange={(e) => setNewModel(e.target.value)} placeholder="添加模型 ID..." aria-label="添加模型 ID" />
                  <Button size="sm" disabled={busy || !newModel.trim()} onClick={async () => {
                    const value = newModel.trim();
                    if (!value) return;
                    await call("POST", `/v1/providers/${provider.id}/models`, { models: [...(provider.selectedModels ?? []), value] });
                    setNewModel("");
                  }}>添加模型</Button>
                </div>
              </>
            ) : null}
          </div>
        );
      })}
    </DataCard>
  );
}
