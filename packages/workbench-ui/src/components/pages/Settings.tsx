import { useEffect, useMemo, useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { Icon, type IconName } from "../../lib/icons";
import { getLocale, setLocale as setActiveLocale, useT, tStatic, type Locale } from "../../lib/i18n";
import { PageBody, PageHeader } from "./Page";
import { DataCard, EmptyState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Select } from "../ui/Form";

type SettingsSection = "appearance" | "workspace" | "runtime" | "security" | "storage" | "app";

const SECTIONS: { id: SettingsSection; icon: IconName; titleKey: string; subtitleKey: string }[] = [
  { id: "appearance", icon: "sun", titleKey: "settings.section.appearance.title", subtitleKey: "settings.section.appearance.subtitle" },
  { id: "workspace", icon: "folder", titleKey: "settings.section.workspace.title", subtitleKey: "settings.section.workspace.subtitle" },
  { id: "runtime", icon: "activity", titleKey: "settings.section.runtime.title", subtitleKey: "settings.section.runtime.subtitle" },
  { id: "security", icon: "shield", titleKey: "settings.section.security.title", subtitleKey: "settings.section.security.subtitle" },
  { id: "storage", icon: "save", titleKey: "settings.section.storage.title", subtitleKey: "settings.section.storage.subtitle" },
  { id: "app", icon: "chip", titleKey: "settings.section.app.title", subtitleKey: "settings.section.app.subtitle" },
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
    <button className="rf-settings-path" type="button" onClick={() => void copy()} title={tStatic("settings.path.copy")}>
      <code>{value}</code>
      <Icon name="copy" size={13} />
    </button>
  );
}

export default function Settings() {
  const { theme, setTheme, density, setDensity, boot, runs, navigate, client } = useWorkbench();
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
            <DataCard title={t("settings.appearance.theme.title")} icon="sun" subtitle={t("settings.appearance.theme.subtitle")}>
              <div className="rf-theme-cards">
                {(["dark", "light", "system"] as const).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    className={`rf-theme-card ${theme === mode ? "is-active" : ""}`}
                    onClick={() => setTheme(mode)}
                  >
                    <span className={`rf-theme-preview is-${mode}`}><i /><i /><i /></span>
                    <strong>{t(`settings.appearance.mode.${mode}`)}</strong>
                    <small>{t(`settings.appearance.mode.${mode}.hint`)}</small>
                  </button>
                ))}
              </div>
            </DataCard>
            <DataCard title={t("settings.appearance.language")} icon="info" subtitle={t("settings.appearance.language.subtitle")}>
              <Field label={t("settings.appearance.language")}>
                <Select value={locale} onChange={(e) => changeLanguage(e.target.value as Locale)} options={[
                  { value: "zh-CN", label: t("settings.appearance.language.zh") },
                  { value: "en", label: t("settings.appearance.language.en") },
                ]} />
              </Field>
            </DataCard>
            <DataCard title={t("settings.appearance.density.title")} icon="list" subtitle={t("settings.appearance.density.subtitle")}>
              <div className="rf-segmented" role="group" aria-label={t("settings.appearance.density.title")}>
                {(["comfortable", "compact"] as const).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    className={`rf-segmented-item ${density === mode ? "is-active" : ""}`}
                    aria-pressed={density === mode}
                    onClick={() => setDensity(mode)}
                  >
                    {t(`settings.appearance.density.${mode}`)}
                  </button>
                ))}
              </div>
              <p className="rf-settings-note">{t("settings.appearance.density.hint")}</p>
            </DataCard>
          </>
        );
      case "workspace":
        return (
          <DataCard title={t("settings.workspace.paths.title")} icon="folder" subtitle={t("settings.workspace.paths.subtitle")}>
            {boot ? (
              <>
                <div className="rf-settings-kv"><span>{t("settings.workspace.root")}</span><CopyablePath value={boot.root} /></div>
                <div className="rf-settings-kv"><span>{t("settings.workspace.historyStore")}</span><CopyablePath value={boot.store.dir} /></div>
                <div className="rf-settings-kv"><span>{t("settings.workspace.historyMode")}</span><code>{boot.history.version === 1 ? "localStorage" : "unknown"}</code></div>
                <div className="rf-settings-kv"><span>{t("settings.workspace.runs")}</span><strong>{t("settings.workspace.runs.count", { n: runs.length })}</strong></div>
              </>
            ) : <LoadingState label={t("settings.app.loading")} />}
          </DataCard>
        );
      case "runtime":
        return (
          <DataCard title={t("settings.runtime.title")} icon="activity" subtitle={t("settings.runtime.subtitle")}>
            <div className="rf-settings-actions">
              <Button icon="refresh" onClick={() => void loadRuntime()} loading={runtimeState === "loading"}>{t("settings.runtime.recheck")}</Button>
              <Button variant="ghost" icon="activity" onClick={() => navigate("/runtime")}>{t("settings.runtime.openDiagnostics")}</Button>
            </div>
            {runtimeState === "error" ? <p className="rf-error-text">{runtimeError}</p> : null}
            {runtimeInfo ? (
              <>
                <div className="rf-settings-kv"><span>{t("settings.runtime.status")}</span><StatusBadge tone={runtimeInfo.status === "live" ? "ok" : runtimeInfo.status === "failed" ? "bad" : "warn"} label={runtimeInfo.status} dot /></div>
                <div className="rf-settings-kv"><span>Python</span><code>{runtimeInfo.runtime?.pythonVersion ?? runtimeInfo.runtime?.pythonPath ?? "—"}</code></div>
                <div className="rf-settings-kv"><span>{t("settings.runtime.sidecar")}</span><code>{runtimeInfo.sidecar?.endpoint ?? t("settings.app.sidecar.offline")}</code></div>
                <div className="rf-settings-kv"><span>{t("settings.runtime.apiKey")}</span><strong>{runtimeInfo.apiKeyPresent ? t("settings.runtime.apiKey.configured") : t("settings.runtime.apiKey.missing")}</strong></div>
                <div className="rf-settings-kv"><span>{t("settings.runtime.capturedAt")}</span><code>{new Date(runtimeInfo.capturedAtUnix * 1000).toLocaleString()}</code></div>
              </>
            ) : <EmptyState icon="activity" title={t("settings.runtime.empty.title")} message={t("settings.runtime.empty.message")} />}
          </DataCard>
        );
      case "security":
        return (
          <DataCard title={t("settings.security.title")} icon="shield" subtitle={t("settings.security.subtitle")}>
            {shell === null ? <LoadingState label={t("settings.security.loading")} /> : (
              <>
                <div className="rf-settings-actions">
                  <Button icon={shell.enabled ? "shield" : "lock"} onClick={() => void toggleShell()}>{shell.enabled ? t("settings.security.disableShell") : t("settings.security.enableShell")}</Button>
                  <StatusBadge tone={shell.enabled ? "warn" : "ok"} label={shell.enabled ? t("settings.security.shellMode") : t("settings.security.pythonMode")} dot />
                </div>
                <p className="rf-hint">{shell.note || t("settings.shell.note")}</p>
                <div className="rf-settings-note">{t("settings.security.note")}</div>
              </>
            )}
          </DataCard>
        );
      case "storage":
        return (
          <DataCard title={t("settings.storage.title")} icon="save" subtitle={t("settings.storage.subtitle")}>
            <div className="rf-settings-kv"><span>{t("settings.storage.history")}</span><code>localStorage · rf.web.history.v1</code></div>
            <div className="rf-settings-kv"><span>{t("settings.storage.theme")}</span><code>localStorage · rf-workbench-theme.v2</code></div>
            <div className="rf-settings-kv"><span>{t("settings.storage.locale")}</span><code>localStorage · rf-workbench-locale</code></div>
            <div className="rf-settings-kv"><span>{t("settings.storage.draft")}</span><code>sessionStorage · agent draft</code></div>
            <div className="rf-settings-note">{t("settings.storage.note")}</div>
          </DataCard>
        );
      case "app":
        return (
          <DataCard title={t("settings.app.cardTitle")} icon="chip" subtitle={t("settings.app.cardSubtitle")}>
            {app ? (
              <>
                <div className="rf-settings-kv"><span>{t("settings.app.name")}</span><strong>{app.name}</strong></div>
                <div className="rf-settings-kv"><span>{t("settings.app.version")}</span><code>{app.version || "—"}</code></div>
                <div className="rf-settings-kv"><span>{t("settings.app.mode")}</span><StatusBadge tone={boot?.sidecar ? "ok" : "warn"} label={app.modeLabel} dot /></div>
                <div className="rf-settings-kv"><span>{t("settings.app.contract")}</span><code>{boot?.contract.schema}</code></div>
                <div className="rf-settings-kv"><span>Python</span><code>{app.runtime?.pythonVersion ?? "—"}</code></div>
                <div className="rf-settings-kv"><span>{t("settings.runtime.sidecar")}</span><code>{boot?.sidecar?.endpoint ?? t("settings.app.sidecar.offline")}</code></div>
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
                <span><strong>{t(item.titleKey)}</strong><small>{t(item.subtitleKey)}</small></span>
              </button>
            ))}
          </aside>
          <main className="rf-settings-content">{content}</main>
        </div>
      </PageBody>
    </>
  );
}
