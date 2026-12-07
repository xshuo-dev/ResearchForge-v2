import { useState } from "react";

import type { SkillSummary } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, LiveGuard, PageGrid } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { SectionTitle } from "./Page";

export default function Skills() {
  const { live, notify, navigate } = useWorkbench();
  const t = useT();
  const [busy, setBusy] = useState<string | null>(null);

  const skills = useAsync(
    () => (live ? live.listSkills().then((result) => result.skills) : Promise.resolve<SkillSummary[]>([])),
    [Boolean(live)],
  );

  const toggle = async (skill: SkillSummary) => {
    if (!live) return;
    const next = skill.enabled ? "disabled" : "enabled";
    setBusy(skill.id);
    try {
      await live.setExtensionState(skill.id, next);
      notify({ tone: "ok", title: next === "enabled" ? t("sk.enabled") : t("sk.disabled"), message: skill.name });
      skills.reload();
    } catch (cause) {
      notify({ tone: "bad", title: t("sk.opFailed"), message: live.errorMessage(cause) });
    } finally {
      setBusy(null);
    }
  };

  const enabled = skills.data?.filter((skill) => skill.enabled) ?? [];

  return (
    <>
      <PageHeader icon="skills" title={t("sk.title")} subtitle={t("sk.subtitle")} />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("sk.needRuntime")} message={t("sk.needRuntimeMsg")} />
        {live ? (
          <>
            <PageGrid cols={3}>
              <DataCard title={t("sk.installed")} icon="skills" subtitle={t("sk.installedCount", { n: skills.data?.length ?? 0 })}>
                {skills.loading ? (
                  <LoadingState label={t("sk.loading")} />
                ) : skills.error ? (
                  <ErrorState message={skills.error} onRetry={skills.reload} />
                ) : skills.data && skills.data.length ? (
                  <ul className="rf-skill-list">
                    {skills.data.map((skill) => (
                      <li key={skill.id} className="rf-skill-item">
                        <div className="rf-skill-main">
                          <StatusBadge tone={skill.enabled ? "ok" : "mute"} label={skill.enabled ? t("sk.enabled") : t("sk.disabled")} dot />
                          <span className="rf-skill-name">{skill.name}</span>
                          <span className="rf-skill-meta">{skill.version} · {skill.publisher}</span>
                        </div>
                        <Button
                          size="sm"
                          icon={skill.enabled ? "lock" : "check"}
                          onClick={() => void toggle(skill)}
                          loading={busy === skill.id}
                        >
                          {skill.enabled ? t("sk.disable") : t("sk.enable")}
                        </Button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="skills" title={t("sk.noSkills")} message={t("sk.noSkillsMsg")} />
                )}
              </DataCard>

              <DataCard title={t("sk.enabledOverview")} icon="chart" subtitle={t("sk.enabledOverviewSub")}>
                {enabled.length ? (
                  <ul className="rf-kv-list">
                    {enabled.map((skill) => (
                      <li key={skill.id}><span>{skill.name}</span><strong>{skill.version}</strong></li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="lock" title={t("sk.noEnabled")} message={t("sk.noEnabledMsg")} />
                )}
                <div className="rf-card-foot">
                  <Button size="sm" icon="market" onClick={() => navigate("/market")}>{t("sk.market")}</Button>
                </div>
              </DataCard>
            </PageGrid>

            <div className="rf-spacer-md" />
            <SectionTitle title={t("sk.license")} hint={t("sk.licenseHint")} />
            <DataCard title={t("sk.source")} icon="shield">
              {skills.data && skills.data.length ? (
                <ul className="rf-kv-list">
                  {skills.data.map((skill) => (
                    <li key={skill.id}>
                      <span>{skill.name}</span>
                      <strong>{skill.licence} · {skill.publisher}</strong>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState icon="shield" title={t("sk.noSource")} message={t("sk.noSourceMsg")} />
              )}
            </DataCard>
          </>
        ) : null}
      </PageBody>
    </>
  );
}
