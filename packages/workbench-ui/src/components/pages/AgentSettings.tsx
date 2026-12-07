import { useEffect, useState } from "react";

import type { AgentProfile } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, LiveGuard } from "./Page";
import { DataCard, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";
import { SectionTitle } from "./Page";
import { useT } from "../../lib/i18n";

export default function AgentSettings() {
  const { live, notify } = useWorkbench();
  const t = useT();
  const [profile, setProfile] = useState<AgentProfile | null>(null);
  const [saving, setSaving] = useState(false);

  const profileState = useAsync(
    () => (live ? live.loadAgentProfile() : Promise.resolve<AgentProfile | null>(null)),
    [Boolean(live)],
  );

  useEffect(() => {
    if (profileState.data) setProfile({ ...profileState.data, writeApproval: profileState.data.writeApproval ?? profileState.data.writeApprovalMode ?? "auto" });
  }, [profileState.data]);

  const save = async () => {
    if (!live || !profile) return;
    setSaving(true);
    try {
      const saved = await live.saveAgentProfile(profile);
      setProfile({ ...saved, writeApproval: saved.writeApproval ?? saved.writeApprovalMode ?? "auto" });
      profileState.reload();
      notify({ tone: "ok", title: t("agent.profileSaved") });
    } catch (cause) {
      notify({ tone: "bad", title: t("agent.saveFailed"), message: live.errorMessage(cause) });
    } finally {
      setSaving(false);
    }
  };

  const approvalModes = [
    { value: "auto", label: t("agent.approvalAuto") },
    { value: "always", label: t("agent.approvalAlways") },
  ];
  const writeModes = [
    { value: "auto", label: t("agent.writeAuto") },
    { value: "always", label: t("agent.writeAlways") },
  ];

  return (
    <>
      <PageHeader icon="agent" title={t("agent.title")} subtitle={t("agent.subtitle")} />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("agent.needLocalRuntime")} message={t("agent.needLocalRuntimeMsg")} />
        {live ? (
          <div className="rf-writing">
            <DataCard title={t("agent.profile")} icon="agent" subtitle={t("agent.profileSub")}>
              {profileState.loading || !profile ? (
                <LoadingState label={t("agent.readingProfile")} />
              ) : profileState.error ? (
                <ErrorState message={profileState.error} onRetry={profileState.reload} />
              ) : profile ? (
                <>
                  <Field label={t("agent.systemPrompt")} hint={t("agent.systemPromptHint")}>
                    <textarea
                      className="rf-textarea"
                      rows={5}
                      value={profile.prompt}
                      onChange={(event) => setProfile({ ...profile, prompt: event.target.value })}
                      placeholder={t("agent.systemPromptPlaceholder")}
                    />
                  </Field>
                  <div className="rf-field-row">
                    <Field label={t("agent.model")} required>
                      <Input value={profile.model} onChange={(event) => setProfile({ ...profile, model: event.target.value })} placeholder={t("agent.modelPlaceholder")} />
                    </Field>
                    <Field label={t("agent.maxIterations")} required>
                      <Input
                        type="number"
                        min={1}
                        value={profile.maxIterations}
                        onChange={(event) => setProfile({ ...profile, maxIterations: Math.max(1, Number(event.target.value) || 1) })}
                      />
                    </Field>
                  </div>
                  <div className="rf-field-row">
                    <Field label={t("agent.approval")} required>
                      <Select
                        value={profile.approvalMode}
                        onChange={(event) => setProfile({ ...profile, approvalMode: event.target.value as "auto" | "always" })}
                        options={approvalModes}
                      />
                    </Field>
                    <Field label={t("agent.writeApproval")} required>
                      <Select
                        value={profile.writeApproval ?? "auto"}
                        onChange={(event) => setProfile({ ...profile, writeApproval: event.target.value as "auto" | "always" })}
                        options={writeModes}
                      />
                    </Field>
                  </div>
                  <div className="rf-form-actions">
                    <Button icon="save" variant="primary" onClick={() => void save()} loading={saving}>{t("agent.saveProfile")}</Button>
                    <Button icon="refresh" onClick={() => profileState.reload()}>{t("agent.reset")}</Button>
                  </div>
                </>
              ) : (
                <ErrorState message={t("agent.profileReadFailed")} onRetry={profileState.reload} />
              )}
            </DataCard>

            <DataCard title={t("agent.policyTitle")} icon="shield" subtitle={t("agent.policySub")}>
              <ul className="rf-kv-list">
                <li><span>{t("agent.approvalAuto")}</span><strong>{t("agent.policyAuto")}</strong></li>
                <li><span>{t("agent.approvalAlways")}</span><strong>{t("agent.policyAlways")}</strong></li>
                <li><span>{t("agent.writeAuto")}</span><strong>{t("agent.policyWriteAuto")}</strong></li>
                <li><span>{t("agent.writeAlways")}</span><strong>{t("agent.policyWriteAlways")}</strong></li>
              </ul>
              <div className="rf-card-foot">
                <StatusBadge tone="info" label={profile ? `${t("agent.current")}${profile.approvalMode}` : "—"} dot />
              </div>
            </DataCard>

            <div className="rf-spacer-md" />
            <SectionTitle title={t("agent.safetyTitle")} hint={t("agent.safetyHint")} />
            <DataCard title={t("agent.suggestion")} icon="lock">
              <p className="rf-hint">{t("agent.suggestionBody")}</p>
            </DataCard>
          </div>
        ) : null}
      </PageBody>
    </>
  );
}
