import { useCallback, useEffect, useState } from "react";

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

/** Local fallback registry for the static web preview (no Python sidecar). */
const LS_KEY = "rf.provider-pool.preview";
const emptyRegistry = (): ProviderRegistry => ({ providers: [], accounts: [], activeProviderId: "", activeAccountId: "" });

function localRequest(method: string, path: string, body?: unknown): unknown {
  const raw = localStorage.getItem(LS_KEY);
  let reg: ProviderRegistry;
  try { reg = raw ? (JSON.parse(raw) as ProviderRegistry) : emptyRegistry(); }
  catch { reg = emptyRegistry(); }
  const payload = (body ?? {}) as Record<string, unknown>;
  const seg = path.replace(/^\/v1\//, "").split("/").filter(Boolean); // providers/...

  const save = (value: unknown = reg) => { localStorage.setItem(LS_KEY, JSON.stringify(value)); return value; };
  const slug = (s: string) => s.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "provider";

  if (seg[0] === "gateway") {
    if (method === "GET" && seg[1] === "status") return { providers: reg.providers.length, accounts: reg.accounts.length, activeProviderId: reg.activeProviderId, activeAccountId: reg.activeAccountId, status: reg.providers.length ? "ok" : "unconfigured" };
    if (method === "GET" && seg[1] === "models") return { object: "list", data: reg.providers.flatMap((p) => (p.selectedModels ?? []).map((m) => ({ id: m, object: "model", owned_by: p.name }))) };
    if (method === "POST" && seg[1] === "chat" && seg[2] === "completions") return { id: "chatcmpl-preview", object: "chat.completion", choices: [{ index: 0, message: { role: "assistant", content: "ok (local preview)" }, finish_reason: "stop" }] };
    throw new Error("unsupported local gateway route");
  }
  if (seg[0] !== "providers") throw new Error("unsupported local route");
  if (seg.length === 2 && seg[1] === "detect" && method === "POST") {
    return { protocol: "openai", models: ["deepseek-chat", "deepseek-reasoner"], error: "" };
  }
  if (seg.length === 2 && seg[1] === "import" && method === "POST") {
    const data = payload as unknown as ProviderRegistry;
    reg = { providers: data.providers ?? [], accounts: data.accounts ?? [], activeProviderId: data.activeProviderId ?? "", activeAccountId: data.activeAccountId ?? "" };
    save(); return reg;
  }
  if (seg.length === 1 && method === "GET") return reg;
  if (seg.length === 1 && method === "POST") {
    const name = String(payload.name ?? "").trim();
    if (!name) throw new Error("provider name is required");
    const id = slug(name);
    if (reg.providers.some((p) => p.id === id)) throw new Error("provider already exists");
    const provider: LlmProvider = {
      id, name, baseUrl: String(payload.baseUrl ?? "").trim(),
      protocol: (payload.protocol as LlmProvider["protocol"]) ?? "openai",
      models: ((payload.models as string[]) ?? []).slice(), selectedModels: ((payload.models as string[]) ?? []).slice(),
    };
    reg.providers.push(provider);
    if (!reg.activeProviderId) reg.activeProviderId = id;
    save(); return { provider };
  }
  const pid = seg[1];
  if (seg.length === 2 && method === "DELETE") {
    reg.providers = reg.providers.filter((p) => p.id !== pid);
    reg.accounts = reg.accounts.filter((a) => a.providerId !== pid);
    if (reg.activeProviderId === pid) reg.activeProviderId = reg.providers[0]?.id ?? "";
    save(); return { ok: true };
  }
  if (seg[2] === "activate" && method === "POST") {
    reg.activeProviderId = pid;
    const acc = reg.accounts.find((a) => a.providerId === pid);
    if (acc) reg.activeAccountId = acc.id;
    save(); return { activeProviderId: pid };
  }
  if (seg[2] === "accounts" && seg.length === 3 && method === "POST") {
    const aid = `${pid}-${reg.accounts.length + 1}`;
    const acc: LlmAccount = {
      id: aid, providerId: pid, label: String(payload.label ?? "API key"),
      keyPrefix: (String(payload.apiKey ?? "").slice(0, 3) + "..."), keySource: "local preview (not stored)",
    };
    reg.accounts.push(acc);
    if (!reg.activeAccountId) reg.activeAccountId = aid;
    save(); return { account: acc };
  }
  if (seg[2] === "accounts" && seg[4] === "activate" && method === "POST") {
    reg.activeAccountId = seg[3];
    const acc = reg.accounts.find((a) => a.id === seg[3]);
    if (acc) reg.activeProviderId = acc.providerId;
    save(); return { activeAccountId: seg[3] };
  }
  if (seg[2] === "accounts" && seg.length === 4 && method === "DELETE") {
    reg.accounts = reg.accounts.filter((a) => a.id !== seg[3]);
    if (reg.activeAccountId === seg[3]) reg.activeAccountId = reg.accounts[0]?.id ?? "";
    save(); return { ok: true };
  }
  if (seg[2] === "models" && seg[3] === "activate" && method === "POST") {
    reg.activeProviderId = pid;
    save(); return { activeModel: String(payload.model ?? ""), activeProviderId: pid };
  }
  if (seg[2] === "models" && method === "POST") {
    const provider = reg.providers.find((p) => p.id === pid);
    if (!provider) throw new Error("unknown provider");
    provider.selectedModels = (payload.models as string[]) ?? [];
    for (const m of provider.selectedModels) if (!provider.models.includes(m)) provider.models.push(m);
    save(); return { provider };
  }
  if (seg[2] === "models" && method === "GET") {
    const provider = reg.providers.find((p) => p.id === pid);
    const known: Record<string, string[]> = {
      deepseek: ["deepseek-chat", "deepseek-reasoner", "deepseek-v4-flash"],
      openai: ["gpt-4o", "gpt-4o-mini", "o1", "o3-mini"],
      qwen: ["qwen-plus", "qwen3.5-27b", "qwen3-max", "qwen-vl-max"],
      glm: ["glm-4-flash", "glm-4.6", "glm-4-plus"],
      anthropic: ["claude-3-5-sonnet-latest", "claude-sonnet-4", "claude-opus-4"],
      gemini: ["gemini-1.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
    };
    const simulated = known[pid] ?? known[(provider?.name ?? "").toLowerCase()] ?? ["model-1", "model-2"];
    const merged = [...new Set([...(provider?.models ?? []), ...simulated])];
    if (provider) {
      provider.models = merged;
      provider.selectedModels = [...new Set([...(provider.selectedModels ?? []), ...merged])];
    }
    save();
    return { models: merged, fetched: simulated.length, preview: true };
  }
  if (seg[2] === "accounts" && seg[4] === "models" && seg[6] === "test" && method === "POST") {
    return { ok: true, reply: "ok", model: decodeURIComponent(seg[5]), preview: true };
  }
  throw new Error("unsupported local route: " + path);
}

export default function ProviderPool() {
  const { live, client, notify } = useWorkbench();
  const t = useT();
  const host = (live ?? client) as Partial<RegistryApi> | null | undefined;
  const backend = typeof host?.providerRequest === "function" ? host.providerRequest : undefined;
  const [localMode, setLocalMode] = useState(!backend);
  const request = useCallback(async (method: string, path: string, body?: unknown) => {
    if (backend) {
      try { return await backend(method, path, body); }
      catch { setLocalMode(true); return localRequest(method, path, body); }
    }
    return localRequest(method, path, body);
  }, [backend]);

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
  const [detectResult, setDetectResult] = useState<string>("");
  const [skipTls, setSkipTls] = useState<Record<string, boolean>>({});
  const [icons, setIcons] = useState<Record<string, string>>({});
  const [modelSettings, setModelSettings] = useState<Record<string, string>>({});
  const [routeGroupOnly, setRouteGroupOnly] = useState(true);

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

  const detectProtocol = async () => {
    if (!customBase.trim()) return;
    setBusy(true); setError(null); setDetectResult("检测中...");
    try {
      const key = accountKey || (registry?.accounts[0] ? "stored" : "");
      const result = (await request("POST", "/v1/providers/detect", {
        baseUrl: customBase, apiKey: key,
      })) as { protocol?: string; models?: string[]; error?: string };
      if (result.protocol) {
        setCustomProtocol(result.protocol);
        setDetectResult(`检测到 ${result.protocol}，找到 ${result.models?.length ?? 0} 个模型`);
      } else {
        setDetectResult(result.error ?? "检测失败");
      }
    } catch (cause) { setDetectResult(client.errorMessage(cause)); }
    finally { setBusy(false); }
  };

  const testAllSelected = async (provider: LlmProvider) => {
    const models = provider.selectedModels ?? [];
    for (const model of models) await testModel(provider, model);
    notify({ tone: "ok", title: "批量测试完成", message: `${models.length} 个模型` });
  };

  const exportConfig = () => {
    if (!registry) return;
    const blob = new Blob([JSON.stringify(registry, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = "researchforge-providers.json"; a.click();
    URL.revokeObjectURL(url);
  };

  const importConfig = async (file: File) => {
    try {
      const data = JSON.parse(await file.text()) as ProviderRegistry;
      await call("POST", "/v1/providers/import", data);
      notify({ tone: "ok", title: "配置已导入" });
    } catch (cause) { notify({ tone: "bad", title: "导入失败", message: client.errorMessage(cause) }); }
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
    <DataCard title="供应商池（Magpie 风格）" icon="model" subtitle={localMode ? "本地预览模式：数据保存在浏览器 localStorage，不会真正调用 API" : "汇集所有订阅与 API Key；额度用完自动轮转下一个账号"}>
      {localMode ? <p className="rf-hint">当前为本地预览模式，配置仅保存在此浏览器。</p> : null}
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
        <Button size="sm" disabled={busy || !customBase.trim()} onClick={() => void detectProtocol()}>检测协议</Button>
        <Button size="sm" variant="primary" disabled={busy || !customName.trim()} onClick={() => void addCustom()}>添加自定义供应商</Button>
      </div>
      {detectResult ? <p className="rf-hint">{detectResult}</p> : null}

      <div className="rf-inline-form">
        <label className="rf-hint"><input type="checkbox" checked={routeGroupOnly} onChange={(e) => setRouteGroupOnly(e.target.checked)} aria-label="只通过路由分组使用" /> 只通过路由分组使用</label>
        <Button size="sm" icon="download" disabled={!registry?.providers?.length} onClick={exportConfig}>导出配置</Button>
        <label className="rf-hint">导入 <input type="file" accept="application/json" aria-label="导入配置" onChange={(e) => { const f = e.target.files?.[0]; if (f) void importConfig(f); }} /></label>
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
              <label className="rf-hint"><input type="checkbox" checked={!!skipTls[provider.id]} onChange={(e) => setSkipTls((p) => ({ ...p, [provider.id]: e.target.checked }))} aria-label={`${provider.name} 不校验证书`} /> 不校验证书</label>
              <label className="rf-hint">图标 <input type="text" value={icons[provider.id] ?? ""} onChange={(e) => setIcons((p) => ({ ...p, [provider.id]: e.target.value }))} placeholder="图标 URL" aria-label={`${provider.name} 图标`} size={12} /></label>
              <div className="rf-provider-actions">
                {registry.activeProviderId !== provider.id ? <Button size="sm" onClick={() => void activateProvider(provider)}>设为当前</Button> : null}
                <Button size="sm" icon="refresh" disabled={busy} onClick={() => void fetchModels(provider.id)}>获取模型</Button>
                <Button size="sm" disabled={busy || !(provider.selectedModels ?? []).length} onClick={() => void testAllSelected(provider)}>测试已选</Button>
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
                        <input className="rf-model-setting" value={modelSettings[`${provider.id}:${model}`] ?? ""} onChange={(e) => setModelSettings((p) => ({ ...p, [`${provider.id}:${model}`]: e.target.value }))} placeholder="别名/参数" aria-label={`${model} 设置`} size={10} />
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
