import { useWorkbench } from "../WorkbenchContext";
import { Icon, type IconName } from "../../lib/icons";
import { useT } from "../../lib/i18n";
import { PageBody, PageHeader, PageGrid, SectionTitle } from "./Page";
import { DataCard, EmptyState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";

export default function Settings() {
  const { theme, toggleTheme, boot, runs, navigate } = useWorkbench();
  const t = useT();

  const app = boot?.app;

  return (
    <>
      <PageHeader icon="settings" title={t("settings.title")} subtitle={t("settings.subtitle")} />
      <PageBody>
        <PageGrid cols={2}>
          <DataCard title={t("settings.appearance.title")} icon="sun" subtitle={t("settings.appearance.subtitle")}>
            <div className="rf-field-row">
              <Button icon={theme === "dark" ? "moon" : "sun"} onClick={toggleTheme}>
                {t("settings.appearance.toggle.label", { theme: theme === "dark" ? t("settings.appearance.toggle.dark") : t("settings.appearance.toggle.light") })}
              </Button>
              <StatusBadge tone="info" label={theme === "dark" ? t("settings.appearance.theme.badge.dark") : t("settings.appearance.theme.badge.light")} dot />
            </div>
            <p className="rf-hint">{t("settings.appearance.hint")}</p>
          </DataCard>

          <DataCard title={t("settings.app.title")} icon="chip" subtitle={t("settings.app.subtitle")}>
            {app ? (
              <ul className="rf-kv-list">
                <li><span>{t("settings.app.mode")}</span><strong>{app.modeLabel}</strong></li>
                <li><span>{t("settings.app.contract")}</span><code>{boot?.contract.schema}</code></li>
                <li><span>{t("settings.app.version")}</span><code>{app.version ?? "—"}</code></li>
                <li><span>{t("settings.app.python")}</span><code>{app.runtime?.pythonVersion ?? "—"}</code></li>
                <li><span>{t("settings.app.sidecar")}</span><strong>{boot?.sidecar ? boot.sidecar.endpoint : t("settings.app.sidecar.offline")}</strong></li>
              </ul>
            ) : (
              <LoadingState label={t("settings.app.loading")} />
            )}
          </DataCard>
        </PageGrid>

        <div className="rf-spacer-md" />

        <SectionTitle title={t("settings.workspace.title")} hint={t("settings.workspace.hint")} />
        <PageGrid cols={2}>
          <DataCard title={t("settings.workspace.root.title")} icon="folder" subtitle={t("settings.workspace.root.subtitle")}>
            {boot ? (
              <ul className="rf-kv-list">
                <li><span>{t("settings.workspace.root.path")}</span><code>{boot.root}</code></li>
                <li><span>{t("settings.workspace.root.history")}</span><code>{boot.store.dir}</code></li>
                <li><span>{t("settings.workspace.root.status")}</span><strong>{boot.store.degraded ? t("settings.workspace.root.status.degraded") : t("settings.workspace.root.status.ok")}</strong></li>
                <li><span>{t("settings.workspace.root.runs")}</span><strong>{`${runs.length} ${t("settings.workspace.runs.suffix")}`}</strong></li>
              </ul>
            ) : (
              <EmptyState icon="folder" title={t("settings.workspace.empty")} />
            )}
          </DataCard>

          <DataCard title={t("settings.shortcuts.title")} icon="list" subtitle={t("settings.shortcuts.subtitle")}>
            <div className="rf-quick-grid">
              {[
                { id: "dashboard", icon: "dashboard", label: t("settings.shortcuts.dashboard") },
                { id: "thesis", icon: "thesis", label: t("settings.shortcuts.thesis") },
                { id: "review", icon: "review", label: t("settings.shortcuts.review") },
                { id: "runtime", icon: "runtime", label: t("settings.shortcuts.runtime") },
                { id: "market", icon: "market", label: t("settings.shortcuts.market") },
                { id: "agent", icon: "agent", label: t("settings.shortcuts.agent") },
              ].map((entry) => (
                <button key={entry.id} className="rf-quick-card" onClick={() => navigate(`/${entry.id}`)}>
                  <span className="rf-quick-icon"><Icon name={entry.icon as IconName} size={18} /></span>
                  <span>{entry.label}</span>
                </button>
              ))}
            </div>
            <p className="rf-hint">{t("settings.shortcuts.hint")}</p>
          </DataCard>
        </PageGrid>
      </PageBody>
    </>
  );
}
