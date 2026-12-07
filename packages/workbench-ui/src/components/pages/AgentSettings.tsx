import { useEffect, useState } from "react";

import type { AgentProfile } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, LiveGuard } from "./Page";
import { DataCard, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";
import { SectionTitle } from "./Page";

export default function AgentSettings() {
  const { live, notify } = useWorkbench();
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
      notify({ tone: "ok", title: "智能体画像已保存" });
    } catch (cause) {
      notify({ tone: "bad", title: "保存失败", message: live.errorMessage(cause) });
    } finally {
      setSaving(false);
    }
  };

  const approvalModes = [
    { value: "auto", label: "自动执行" },
    { value: "always", label: "执行前审批" },
  ];
  const writeModes = [
    { value: "auto", label: "直接写入" },
    { value: "always", label: "写入前审批" },
  ];

  return (
    <>
      <PageHeader icon="agent" title="智能体设置" subtitle="智能体画像、审批策略与执行参数" />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="智能体画像存储于本机，当前宿主没有可用运行时。" />
        {live ? (
          <div className="rf-writing">
            <DataCard title="智能体画像" icon="agent" subtitle="模型、提示词与审批策略">
              {profileState.loading || !profile ? (
                <LoadingState label="读取画像…" />
              ) : profileState.error ? (
                <ErrorState message={profileState.error} onRetry={profileState.reload} />
              ) : profile ? (
                <>
                  <Field label="系统提示词" hint="决定智能体的角色与行为边界，保存后立即生效。">
                    <textarea
                      className="rf-textarea"
                      rows={5}
                      value={profile.prompt}
                      onChange={(event) => setProfile({ ...profile, prompt: event.target.value })}
                      placeholder="例如：你是一名严谨的学术写作助手，所有结论需附可核验来源。"
                    />
                  </Field>
                  <div className="rf-field-row">
                    <Field label="模型" required>
                      <Input value={profile.model} onChange={(event) => setProfile({ ...profile, model: event.target.value })} placeholder="模型标识" />
                    </Field>
                    <Field label="最大迭代" required>
                      <Input
                        type="number"
                        min={1}
                        value={profile.maxIterations}
                        onChange={(event) => setProfile({ ...profile, maxIterations: Math.max(1, Number(event.target.value) || 1) })}
                      />
                    </Field>
                  </div>
                  <div className="rf-field-row">
                    <Field label="执行审批" required>
                      <Select
                        value={profile.approvalMode}
                        onChange={(event) => setProfile({ ...profile, approvalMode: event.target.value as "auto" | "always" })}
                        options={approvalModes}
                      />
                    </Field>
                    <Field label="写入审批" required>
                      <Select
                        value={profile.writeApproval ?? "auto"}
                        onChange={(event) => setProfile({ ...profile, writeApproval: event.target.value as "auto" | "always" })}
                        options={writeModes}
                      />
                    </Field>
                  </div>
                  <div className="rf-form-actions">
                    <Button icon="save" variant="primary" onClick={() => void save()} loading={saving}>保存画像</Button>
                    <Button icon="refresh" onClick={() => profileState.reload()}>重置</Button>
                  </div>
                </>
              ) : (
                <ErrorState message="画像读取失败" onRetry={profileState.reload} />
              )}
            </DataCard>

            <DataCard title="策略说明" icon="shield" subtitle="审批策略对执行与写入的影响">
              <ul className="rf-kv-list">
                <li><span>自动执行</span><strong>直接启动任务，无需逐次确认</strong></li>
                <li><span>执行前审批</span><strong>每次启动运行前需人工确认</strong></li>
                <li><span>直接写入</span><strong>文件改动直接落盘</strong></li>
                <li><span>写入前审批</span><strong>任何写入先提交审批，批准后生效</strong></li>
              </ul>
              <div className="rf-card-foot">
                <StatusBadge tone="info" label={profile ? `当前：${profile.approvalMode}` : "—"} dot />
              </div>
            </DataCard>

            <div className="rf-spacer-md" />
            <SectionTitle title="安全提示" hint="审批策略决定智能体的自主边界" />
            <DataCard title="建议" icon="lock">
              <p className="rf-hint">生产环境建议开启“执行前审批”与“写入前审批”，所有文件改动与工具调用都会先进入人工审核队列，在“审核”页面决策。</p>
            </DataCard>
          </div>
        ) : null}
      </PageBody>
    </>
  );
}
