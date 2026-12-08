import { useEffect, useMemo, useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { Icon, type IconName } from "../../lib/icons";
import { getLocale, setLocale as setActiveLocale, useT, type Locale } from "../../lib/i18n";
import { PageBody, PageHeader } from "./Page";
import { DataCard, EmptyState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Select } from "../ui/Form";

type SettingsSection = "appearance" | "workspace" | "runtime" | "security" | "storage" | "app";

const SECTIONS: { id: SettingsSection; icon: IconName; title: string; subtitle: string }[] = [
  { id: "appearance", icon: "sun", title: "外观", subtitle: "主题与语言" },
  { id: "workspace", icon: "folder", title: "工作区", subtitle: "路径与历史" },
  { id: "runtime", icon: "activity", title: "运行环境", subtitle: "Python 与侧车" },
  { id: "security", icon: "shield", title: "安全与权限", subtitle: "执行审批策略" },
  { id: "storage", icon: "save", title: "存储与数据", subtitle: "持久化状态" },
  { id: "app", icon: "chip", title: "应用信息", subtitle: "版本与契约" },
];

function CopyablePath({ value }: { value: string }) {
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      /* clipboard may be unavailable in a web preview; the path stays selectable */
    }
  };
  return (
    <button className="rf-settings-path" type="button" onClick={() => void copy()} title="复制路径">
      <code>{value}</code>
      <Icon name="copy" size={13} />
    </button>
  );
}

export default function Settings() {
  const { theme, setTheme, boot, runs, navigate, client } = useWorkbench();
  const t = useT();
  const [section, setSection] = useState<SettingsSection>("appearance");
  const [locale, setLocale] = useState<Locale>(getLocale());
  const [shell, setShell] = useState<{ enabled: boolean; label: string; note?: string } | null>(null);
  const [runtimeInfo, setRuntimeInfo] = useState<Awaited<ReturnType<NonNullable<typeof client.runtimeInfo>>> | null>(null);
  const [runtimeState, setRuntimeState] = useState<"idle" | "loading" | "error">("idle");
  const [runtimeError, setRuntimeError] = useState("");

  const app = boot?.app;

  const changeLanguage = (next: Locale) => {
    setLocale(next);
    setActiveLocale(next);
  };

  const loadRuntime = async () => {
    if (!client?.runtimeInfo) return;
    setRuntimeState("loading");
    setRuntimeError("");
    try {
      setRuntimeInfo(await client.runtimeInfo());
      setRuntimeState("idle");
    } catch (error) {
      setRuntimeError(client.errorMessage(error));
      setRuntimeState("error");
    }
  };

  useEffect(() => {
    let active = true;
    client?.shellPolicy?.()
      .then((policy) => { if (active) setShell(policy); })
      .catch(() => { if (active) setShell(null); });
    void loadRuntime();
    return () => { active = false; };
  }, [client]);

  const toggleShell = async () => {
    if (!client?.setShellPolicy || shell === null) return;
    const next = await client.setShellPolicy(!shell.enabled);
    setShell(next);
  };

  const content = useMemo(() => {
    switch (section) {
      case "appearance":
        return (
          <>
            <DataCard title="主题模式" icon="sun" subtitle="主题持久化到本机，立即生效">
              <div className="rf-theme-cards">
                {(["dark", "light", "system"] as const).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    className={`rf-theme-card ${theme === mode ? "is-active" : ""}`}
                    onClick={() => setTheme(mode)}
                  >
                    <span className={`rf-theme-preview is-${mode}`}><i /><i /><i /></span>
                    <strong>{mode === "dark" ? "纯黑" : mode === "light" ? "浅色" : "跟随系统"}</strong>
                    <small>{mode === "dark" ? "#000000" : mode === "light" ? "#FAFAFA" : "自动匹配"}</small>
                  </button>
                ))}
              </div>
            </DataCard>
            <DataCard title="语言" icon="info" subtitle="切换后全站即时更新">
              <Field label={t("settings.appearance.language")}>
                <Select value={locale} onChange={(e) => changeLanguage(e.target.value as Locale)} options={[
                  { value: "zh-CN", label: t("settings.appearance.language.zh") },
                  { value: "en", label: t("settings.appearance.language.en") },
                ]} />
              </Field>
            </DataCard>
          </>
        );
      case "workspace":
        return (
          <DataCard title="工作区路径" icon="folder" subtitle="来自 bootstrap 的真实路径">
            {boot ? (
              <>
                <div className="rf-settings-kv"><span>工作区根</span><CopyablePath value={boot.root} /></div>
                <div className="rf-settings-kv"><span>历史存储</span><CopyablePath value={boot.store.dir} /></div>
                <div className="rf-settings-kv"><span>历史模式</span><code>{boot.history.version === 1 ? "localStorage" : "unknown"}</code></div>
                <div className="rf-settings-kv"><span>运行记录</span><strong>{runs.length} 条</strong></div>
              </>
            ) : <LoadingState label={t("settings.app.loading")} />}
          </DataCard>
        );
      case "runtime":
        return (
          <DataCard title="运行环境诊断" icon="activity" subtitle="真实 sidecar/Python 状态，不缓存假数据">
            <div className="rf-settings-actions">
              <Button icon="refresh" onClick={() => void loadRuntime()} loading={runtimeState === "loading"}>重新检测</Button>
              <Button variant="ghost" icon="activity" onClick={() => navigate("/runtime")}>查看诊断</Button>
            </div>
            {runtimeState === "error" ? <p className="rf-error-text">{runtimeError}</p> : null}
            {runtimeInfo ? (
              <>
                <div className="rf-settings-kv"><span>运行状态</span><StatusBadge tone={runtimeInfo.status === "live" ? "ok" : runtimeInfo.status === "failed" ? "bad" : "warn"} label={runtimeInfo.status} dot /></div>
                <div className="rf-settings-kv"><span>Python</span><code>{runtimeInfo.runtime?.pythonVersion ?? runtimeInfo.runtime?.pythonPath ?? "—"}</code></div>
                <div className="rf-settings-kv"><span>侧车</span><code>{runtimeInfo.sidecar?.endpoint ?? "未连接"}</code></div>
                <div className="rf-settings-kv"><span>密钥</span><strong>{runtimeInfo.apiKeyPresent ? "已配置" : "未配置"}</strong></div>
                <div className="rf-settings-kv"><span>诊断时间</span><code>{new Date(runtimeInfo.capturedAtUnix * 1000).toLocaleString()}</code></div>
              </>
            ) : <EmptyState icon="activity" title="无诊断信息" message="当前 host 未提供运行时诊断。" />}
          </DataCard>
        );
      case "security":
        return (
          <DataCard title="Shell 执行权限" icon="shield" subtitle="保持人工审批，不绕过安全边界">
            {shell === null ? <LoadingState label="读取策略中…" /> : (
              <>
                <div className="rf-settings-actions">
                  <Button icon={shell.enabled ? "shield" : "lock"} onClick={() => void toggleShell()}>{shell.enabled ? "关闭 Shell 执行" : "开启 Shell 执行"}</Button>
                  <StatusBadge tone={shell.enabled ? "warn" : "ok"} label={shell.enabled ? "cmd.exe（需批准）" : "仅 Python"} dot />
                </div>
                <p className="rf-hint">{shell.note || t("settings.shell.note")}</p>
                <div className="rf-settings-note">所有非 Python 命令仍需人工逐项批准；此开关只改变可用能力，不绕过审批。</div>
              </>
            )}
          </DataCard>
        );
      case "storage":
        return (
          <DataCard title="本地存储" icon="save" subtitle="只展示真实存在的持久化">
            <div className="rf-settings-kv"><span>运行历史</span><code>localStorage · rf.web.history.v1</code></div>
            <div className="rf-settings-kv"><span>主题偏好</span><code>localStorage · rf-workbench-theme.v2</code></div>
            <div className="rf-settings-kv"><span>语言偏好</span><code>localStorage · rf-workbench-locale</code></div>
            <div className="rf-settings-kv"><span>本地草稿</span><code>sessionStorage · agent draft</code></div>
            <div className="rf-settings-note">没有实现的云端同步、缓存清理和加密存储不会在这里伪装成可用功能。</div>
          </DataCard>
        );
      case "app":
        return (
          <DataCard title="应用信息" icon="chip" subtitle="来自 bootstrap 的真实应用状态">
            {app ? (
              <>
                <div className="rf-settings-kv"><span>应用</span><strong>{app.name}</strong></div>
                <div className="rf-settings-kv"><span>版本</span><code>{app.version || "—"}</code></div>
                <div className="rf-settings-kv"><span>模式</span><StatusBadge tone={boot?.sidecar ? "ok" : "warn"} label={app.modeLabel} dot /></div>
                <div className="rf-settings-kv"><span>契约</span><code>{boot?.contract.schema}</code></div>
                <div className="rf-settings-kv"><span>Python</span><code>{app.runtime?.pythonVersion ?? "—"}</code></div>
                <div className="rf-settings-kv"><span>侧车</span><code>{boot?.sidecar?.endpoint ?? t("settings.app.sidecar.offline")}</code></div>
              </>
            ) : <LoadingState label={t("settings.app.loading")} />}
          </DataCard>
        );
    }
  }, [section, theme, setTheme, locale, boot, runs, navigate, client, runtimeInfo, runtimeState, runtimeError, shell, t]);

  return (
    <>
      <PageHeader icon="settings" title={t("settings.title")} subtitle={t("settings.subtitle")} />
      <PageBody padded={false}>
        <div className="rf-settings-shell">
          <aside className="rf-settings-nav">
            {SECTIONS.map((item) => (
              <button key={item.id} type="button" className={`rf-settings-nav-item ${section === item.id ? "is-active" : ""}`} onClick={() => setSection(item.id)}>
                <Icon name={item.icon} size={16} />
                <span><strong>{item.title}</strong><small>{item.subtitle}</small></span>
              </button>
            ))}
          </aside>
          <main className="rf-settings-content">{content}</main>
        </div>
      </PageBody>
    </>
  );
}
