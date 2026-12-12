import { useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import type { ProviderStatus, ProviderTestResult, RuntimeInfo } from "../../../../contracts/ts/index";
import { PageBody, PageHeader, PageGrid, StatCard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";
import { useT } from "../../lib/i18n";
import ProviderPool from "./ProviderPool";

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
  importProviderEnv: () => Promise<{ provider: ProviderStatus; imported: Record<string, unknown> }>;
  providerRequest: (method: string, path: string, body?: unknown) => Promise<unknown>;
};

export default function Models() {
  const { live, client, navigate, notify } = useWorkbench();
  const t = useT();

  const runtime = useAsync(
    () => (live?.runtimeInfo ? live.runtimeInfo() : client.runtimeInfo ? client.runtimeInfo() : Promise.resolve<RuntimeInfo | null>(null)),
    [live?.runtimeInfo, client.runtimeInfo],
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
  const [importingEnv, setImportingEnv] = useState(false);
  const [testResult, setTestResult] = useState<ProviderTestResult | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [rotating, setRotating] = useState(false);
  const [rotateKey, setRotateKey] = useState("");
  const [rotateBusy, setRotateBusy] = useState(false);
  // Multi-model management (Magpie-style)
  const [newModel, setNewModel] = useState("");
  const [modelBusy, setModelBusy] = useState(false);
  const [testingModels, setTestingModels] = useState<Record<string, string | null>>({});
  const [group, setGroup] = useState<"all" | "selected" | "recent">("all");

  const status = providerStatus.data ?? null;
  const models: string[] = status?.models ?? (status?.model ? [status.model] : []);
  const activeModel: string = status?.activeModel ?? status?.model ?? "";

  const onProviderChange = (value: string) => {
    setProvider(value);
    setBaseUrl(DEFAULT_BASE_URLS[value] ?? "");
    setModel(DEFAULT_MODELS[value] ?? "");
    setFormError(null);
    setTestResult(null);
  };

  /** Call a provider sub-route through the host's raw provider request bridge. */
  const callProvider = async (method: string, path: string, body?: unknown) => {
    const fn = providerFn("providerRequest");
    if (!fn) throw new Error(t("models.providerConfigMissing"));
    return await (fn as ProviderApi["providerRequest"])(method, path, body);
  };

  const addModel = async () => {
    const value = newModel.trim();
    if (!value) return;
    setModelBusy(true);
    setFormError(null);
    try {
      await callProvider("POST", "/v1/provider/models", { model: value });
      setNewModel("");
      await providerStatus.reload();
      notify({ tone: "ok", title: t("models.modelAdded"), message: value });
    } catch (cause) {
      setFormError(client.errorMessage(cause));
    } finally {
      setModelBusy(false);
    }
  };

  const removeModel = async (value: string) => {
    setModelBusy(true);
    setFormError(null);
    try {
      await callProvider("DELETE", `/v1/provider/models/${encodeURIComponent(value)}`);
      await providerStatus.reload();
      notify({ tone: "ok", title: t("models.modelRemoved"), message: value });
    } catch (cause) {
      setFormError(client.errorMessage(cause));
      notify({ tone: "warn", title: t("models.modelCannotRemoveActive"), message: client.errorMessage(cause) });
    } finally {
      setModelBusy(false);
    }
  };

  const activateModel = async (value: string) => {
    setModelBusy(true);
    setFormError(null);
    try {
      await callProvider("POST", "/v1/provider/model/activate", { model: value });
      await providerStatus.reload();
      notify({ tone: "ok", title: t("models.modelActivated"), message: value });
    } catch (cause) {
      setFormError(client.errorMessage(cause));
    } finally {
      setModelBusy(false);
    }
  };

  const refreshModels = async () => {
    setModelBusy(true);
    setFormError(null);
    try {
      await callProvider("POST", "/v1/provider/models/refresh", {});
      await providerStatus.reload();
      notify({ tone: "ok", title: t("models.modelsRefreshed") });
    } catch (cause) {
      setFormError(client.errorMessage(cause));
    } finally {
      setModelBusy(false);
    }
  };

  const clearModels = async () => {
    // Keep only the active model; removing it is disallowed by the backend.
    for (const value of models) {
      if (value && value !== activeModel) {
        try { await callProvider("DELETE", `/v1/provider/models/${encodeURIComponent(value)}`); } catch { /* best effort */ }
      }
    }
    await providerStatus.reload();
  };

  const testModel = async (value: string) => {
    setTestingModels((prev) => ({ ...prev, [value]: "running" }));
    try {
      await callProvider("POST", "/v1/provider/model/test", { model: value });
      setTestingModels((prev) => ({ ...prev, [value]: "ok" }));
    } catch (cause) {
      setTestingModels((prev) => ({ ...prev, [value]: client.errorMessage(cause) }));
    }
  };

  const handleSave = async () => {
    const fn = providerFn("setProviderConfig");
    if (!fn) {
      setFormError(t("models.providerConfigMissing"));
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
      notify({ tone: "ok", title: t("models.providerSaved"), message: `${next.provider} · ${next.model}` });
    } catch (cause) {
      setFormError(client.errorMessage(cause));
    } finally {
      setSaving(false);
    }
  };

  const handleImportEnv = async () => {
    const fn = providerFn("importProviderEnv");
    if (!fn) {
      setFormError(t("models.importEnvMissing"));
      return;
    }
    setImportingEnv(true);
    setFormError(null);
    try {
      const result = (await fn()) ?? {
        provider: null,
        imported: {},
      };
      const fields = Object.keys(result.imported ?? {});
      await providerStatus.reload();
      if (fields.length === 0) {
        notify({ tone: "warn", title: t("models.importEnvNothing"), message: t("models.importEnvNothingHint") });
      } else {
        notify({
          tone: "ok",
          title: t("models.importEnvDone"),
          message: fields.join(", "),
        });
      }
    } catch (cause) {
      setFormError(client.errorMessage(cause));
      notify({ tone: "bad", title: t("models.importEnvFailed"), message: client.errorMessage(cause) });
    } finally {
      setImportingEnv(false);
    }
  };

  /** Age of the stored key in days, or null when the backend has no rotation record. */
  const rotationAgeDays = (() => {
    const raw = status?.keyRotatedAt;
    if (!raw) return null;
    const at = Date.parse(raw);
    if (Number.isNaN(at)) return null;
    return Math.max(0, Math.floor((Date.now() - at) / 86_400_000));
  })();

  const rotationOverdue = rotationAgeDays !== null && rotationAgeDays >= 90;

  const handleRotateKey = async () => {
    const fn = providerFn("setProviderConfig");
    if (!fn) {
      setFormError(t("models.providerConfigMissing"));
      return;
    }
    const nextKey = rotateKey.trim();
    if (!nextKey) {
      setFormError(t("models.rotateNeedsKey"));
      return;
    }
    setRotateBusy(true);
    setFormError(null);
    try {
      // Only the key changes: provider/baseUrl/model come from what is already stored,
      // so rotating a leaked key cannot silently repoint the workspace at another model.
      const next = await (fn as (req: { provider: string; baseUrl: string; model: string; apiKey: string }) => Promise<ProviderStatus>)({
        provider: status?.provider ?? provider,
        baseUrl: status?.baseUrl ?? baseUrl,
        model: status?.model ?? model,
        apiKey: nextKey,
      });
      setRotateKey("");
      setRotating(false);
      await providerStatus.reload();
      notify({ tone: "ok", title: t("models.rotateDone"), message: `${next.provider} · ${next.keyPrefix}` });
    } catch (cause) {
      setFormError(client.errorMessage(cause));
      notify({ tone: "bad", title: t("models.rotateFailed"), message: client.errorMessage(cause) });
    } finally {
      setRotateBusy(false);
    }
  };

  const handleTest = async () => {
    const fn = providerFn("testProviderConnection");
    if (!fn) {
      setFormError(t("models.testMissing"));
      return;
    }
    setTesting(true);
    setFormError(null);
    setTestResult(null);
    try {
      const result = (await fn()) as ProviderTestResult;
      setTestResult(result);
      if (result.ok) {
        notify({ tone: "ok", title: t("models.testOkTitle"), message: `${result.elapsedSeconds}s · ${result.reply ?? "ok"}` });
      } else {
        notify({ tone: "bad", title: t("models.testFailTitle"), message: result.error ?? t("models.unknownError") });
      }
    } catch (cause) {
      setFormError(client.errorMessage(cause));
    } finally {
      setTesting(false);
    }
  };

  return (
    <>
      <PageHeader icon="model" title={t("models.title")} subtitle={t("models.subtitle")} />
      <PageBody>
        <ProviderPool />
        <div className="rf-spacer-md" />

        <PageGrid cols={3}>
          <StatCard
            label={t("models.runtimeMode")}
            value={info?.status ?? "—"}
            hint={info?.runtime ? `Python ${info.runtime.pythonVersion}` : t("models.notConnectedRuntime")}
            icon="runtime"
            tone={info?.status === "live" ? "ok" : info?.status === "failed" ? "bad" : "warn"}
          />
          <StatCard
            label={t("models.sidecar")}
            value={info?.sidecar ? `PID ${info.sidecar.pid}` : t("models.sidecarNotConnected")}
            hint={info?.sidecar ? info.sidecar.endpoint : t("models.sidecarNotStarted")}
            icon="plug"
            tone={info?.sidecar ? "ok" : "warn"}
          />
          <StatCard
            label={t("models.apiKey")}
            value={status ? (status.keyPresent ? t("models.apiKeyConfigured") : t("models.apiKeyNotConfigured")) : t("models.apiKeyNotDetected")}
            hint={t("models.apiKeyHint")}
            icon="key"
            tone={status ? (status.keyPresent ? "ok" : "mute") : "mute"}
          />
        </PageGrid>

        <div className="rf-spacer-md" />

        <SectionTitle title={t("models.providerConfig")} hint={t("models.providerConfigHint")} />
        <DataCard title={t("models.modelAccess")} icon="model" subtitle={t("models.modelAccessSub")}>
          <div className="rf-form-grid">
            <Field label={t("models.provider")} required>
              <Select value={provider} onChange={(event) => onProviderChange(event.target.value)} options={PROVIDER_OPTIONS} />
            </Field>
            <Field label={t("models.baseUrl")} hint={t("models.baseUrlHint")}>
              <Input icon="link" value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://..." />
            </Field>
            <Field label={t("models.modelId")} required>
              <Input icon="model" value={model} onChange={(event) => setModel(event.target.value)} placeholder={t("models.modelPlaceholder")} />
            </Field>
            <Field label={t("models.apiKeyField")} hint={t("models.apiKeyFieldHint")}>
              <Input icon="key" type="password" value={apiKey} onChange={(event) => setApiKey(event.target.value)} placeholder="sk-..." autoComplete="off" />
            </Field>
          </div>

          {status ? (
            <ul className="rf-kv-list">
              <li><span>{t("models.currentProvider")}</span><strong>{status.provider}</strong></li>
              <li><span>{t("models.currentBaseUrl")}</span><code>{status.baseUrl}</code></li>
              <li><span>{t("models.currentModel")}</span><code>{status.model}</code></li>
              <li><span>{t("models.keySource")}</span><code>{status.keySource}</code></li>
              <li><span>{t("models.keyStatus")}</span>
                <StatusBadge tone={status.keyPresent ? "ok" : "mute"} label={status.keyPresent ? `${t("models.keyLoaded")} · ${t("models.keyLoadedPrefix")} ${status.keyPrefix}` : t("models.keyNotLoaded")} />
              </li>
            </ul>
          ) : (
            <EmptyState icon="key" title={t("models.providerStatusEmptyTitle")} message={t("models.providerStatusEmptyMsg")} />
          )}

          {formError ? <p className="rf-form-error">{formError}</p> : null}

          {testResult ? (
            <div className={`rf-test-result ${testResult.ok ? "is-ok" : "is-bad"}`}>
              <strong>{testResult.ok ? t("models.testOk") : t("models.testFail")}</strong>
              {testResult.elapsedSeconds !== undefined ? <span>{t("models.testElapsed")} {testResult.elapsedSeconds}s</span> : null}
              {testResult.reply ? <code>{testResult.reply}</code> : null}
              {testResult.error ? <span className="rf-tone-bad">{testResult.error}</span> : null}
            </div>
          ) : null}

          <div className="rf-card-foot">
            <Button size="sm" icon="save" variant="primary" disabled={saving} onClick={() => void handleSave()}>
              {saving ? t("models.saveConfigSaving") : t("models.saveConfig")}
            </Button>
            <Button size="sm" icon="check" disabled={testing} onClick={() => void handleTest()}>
              {testing ? t("models.testConnectionTesting") : t("models.testConnection")}
            </Button>
            <Button size="sm" icon="download" disabled={importingEnv} onClick={() => void handleImportEnv()}>
              {importingEnv ? t("models.importEnvRunning") : t("models.importEnv")}
            </Button>
          </div>
          <p className="rf-hint">{t("models.importEnvHint")}</p>
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title={t("models.modelList")} hint={t("models.modelListSub")} />
        <DataCard title={t("models.modelList")} icon="model" subtitle={t("models.modelListSub")}>
          {/* group tabs */}
          <div className="rf-chip-row">
            {(["all", "selected", "recent"] as const).map((key) => (
              <button
                key={key}
                type="button"
                className={`rf-chip ${group === key ? "is-active" : ""}`}
                onClick={() => setGroup(key)}
              >
                {key === "all" ? t("models.groupAll") : key === "selected" ? t("models.groupUnselected") : t("models.groupRecentlyAdded")}
              </button>
            ))}
          </div>

          {/* model chips */}
          <div className="rf-chip-row rf-model-chips">
            {models.length === 0 ? (
              <span className="rf-hint">{t("models.modelsEmpty")}</span>
            ) : models.map((value, index) => {
              const isActive = value === activeModel;
              const visible = group === "all" || (group === "selected" ? isActive : index < 3);
              if (!visible) return null;
              const testState = testingModels[value];
              return (
                <span key={value} className={`rf-chip rf-model-chip ${isActive ? "is-active" : ""}`}>
                  <span className="rf-model-chip-label">{value}</span>
                  {isActive ? <span className="rf-model-chip-badge">{t("models.modelActive")}</span> : null}
                  {testState ? <span className="rf-model-chip-test">{testState === "running" ? "…" : testState === "ok" ? "✓" : "!"}</span> : null}
                  {!isActive ? (
                    <button type="button" className="rf-chip-action" disabled={modelBusy} onClick={() => void activateModel(value)} title={t("models.modelSetActive")}>✓</button>
                  ) : null}
                  <button type="button" className="rf-chip-action" disabled={modelBusy} onClick={() => void testModel(value)} title={t("models.testConnection")}>⌁</button>
                  {!isActive ? (
                    <button type="button" className="rf-chip-action is-danger" disabled={modelBusy} onClick={() => void removeModel(value)} title={t("models.removeModel")}>×</button>
                  ) : null}
                </span>
              );
            })}
          </div>

          {/* add model */}
          <div className="rf-inline-form">
            <Input icon="model" value={newModel} onChange={(event) => setNewModel(event.target.value)} placeholder={t("models.addModelId")} aria-label={t("models.addModelId")} onKeyDown={(event) => { if (event.key === "Enter") void addModel(); }} />
            <Button size="sm" variant="primary" icon="plus" disabled={modelBusy || !newModel.trim()} onClick={() => void addModel()}>{t("models.addModel")}</Button>
          </div>

          {/* endpoints */}
          {status?.baseUrl ? (
            <ul className="rf-kv-list rf-endpoints">
              <li><span>OpenAI</span><code>{status.baseUrl.replace(/\/$/, "")}/chat/completions</code></li>
              <li><span>Responses</span><code>{status.baseUrl.replace(/\/$/, "")}/responses</code></li>
              <li><span>Anthropic</span><code>{status.baseUrl.replace(/\/$/, "")}/anthropic</code></li>
            </ul>
          ) : null}

          <div className="rf-card-foot">
            <Button size="sm" icon="refresh" disabled={modelBusy} onClick={() => void refreshModels()}>{t("models.refreshModels")}</Button>
            <Button size="sm" icon="close" disabled={modelBusy} onClick={() => void clearModels()}>{t("models.clearModels")}</Button>
            <Button size="sm" icon="check" disabled={modelBusy} onClick={() => { for (const value of models) void testModel(value); }}>{t("models.testAllModels")}</Button>
          </div>
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title={t("models.rotateTitle")} hint={t("models.rotateHint")} />
        <DataCard title={t("models.rotateCard")} icon="key" subtitle={t("models.rotateCardSub")}>
          <ul className="rf-kv-list">
            <li>
              <span>{t("models.rotateLast")}</span>
              <strong>{status?.keyRotatedAt ? status.keyRotatedAt : t("models.rotateNever")}</strong>
            </li>
            <li>
              <span>{t("models.rotateAge")}</span>
              <StatusBadge
                tone={rotationOverdue ? "bad" : rotationAgeDays === null ? "mute" : "ok"}
                label={rotationAgeDays === null ? t("models.rotateUnknown") : t("models.rotateDays", { n: rotationAgeDays })}
              />
            </li>
          </ul>
          {rotationOverdue ? <p className="rf-hint rf-tone-bad">{t("models.rotateOverdue")}</p> : null}
          {rotating ? (
            <div className="rf-form-grid">
              <Field label={t("models.rotateNewKey")} hint={t("models.rotateNewKeyHint")}>
                <Input
                  icon="key"
                  type="password"
                  value={rotateKey}
                  onChange={(event) => setRotateKey(event.target.value)}
                  placeholder="sk-..."
                  autoComplete="off"
                />
              </Field>
            </div>
          ) : null}
          <div className="rf-card-foot">
            {rotating ? (
              <>
                <Button size="sm" icon="check" variant="primary" disabled={rotateBusy} onClick={() => void handleRotateKey()}>
                  {rotateBusy ? t("models.rotateRunning") : t("models.rotateConfirm")}
                </Button>
                <Button
                  size="sm"
                  icon="close"
                  disabled={rotateBusy}
                  onClick={() => {
                    setRotating(false);
                    setRotateKey("");
                  }}
                >
                  {t("models.rotateCancel")}
                </Button>
              </>
            ) : (
              <Button size="sm" icon="key" disabled={!status} onClick={() => setRotating(true)}>
                {t("models.rotateAction")}
              </Button>
            )}
          </div>
        </DataCard>

        <div className="rf-spacer-md" />

        <SectionTitle title={t("models.runtimeDiagnostics")} hint={t("models.runtimeDiagnosticsHint")} />
        <DataCard title={t("models.interpreter")} icon="runtime" subtitle={t("models.interpreterSub")}>
          {runtime.loading ? (
            <LoadingState label={t("models.readingRuntime")} />
          ) : runtime.error ? (
            <ErrorState message={runtime.error} onRetry={runtime.reload} />
          ) : info ? (
            <ul className="rf-kv-list">
              <li><span>{t("models.status")}</span><strong>{info.status}</strong></li>
              <li><span>{t("models.python")}</span><code>{info.runtime?.pythonPath ?? "—"}</code></li>
              <li><span>{t("models.version")}</span><code>{info.runtime?.pythonVersion ?? "—"}</code></li>
              <li><span>{t("models.workspaceRoot")}</span><code>{info.workspaceRoot}</code></li>
              <li><span>{t("models.process")}</span><strong>{info.processId}</strong></li>
              {info.error ? <li><span>{t("models.error")}</span><strong className="rf-tone-bad">{info.error}</strong></li> : null}
            </ul>
          ) : (
            <EmptyState icon="runtime" title={t("models.hostNoDiagnosticsTitle")} message={t("models.hostNoDiagnosticsMsg")} />
          )}
          <div className="rf-card-foot">
            <Button size="sm" icon="runtime" onClick={() => navigate("/runtime")}>{t("models.openRuntime")}</Button>
          </div>
        </DataCard>
      </PageBody>
    </>
  );
}
