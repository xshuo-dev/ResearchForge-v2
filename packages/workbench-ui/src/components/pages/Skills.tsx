import { useState } from "react";

import type { SkillSummary } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, LiveGuard, PageGrid } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { SectionTitle } from "./Page";

export default function Skills() {
  const { live, notify, navigate } = useWorkbench();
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
      notify({ tone: "ok", title: next === "enabled" ? "已启用" : "已停用", message: skill.name });
      skills.reload();
    } catch (cause) {
      notify({ tone: "bad", title: "操作失败", message: live.errorMessage(cause) });
    } finally {
      setBusy(null);
    }
  };

  const enabled = skills.data?.filter((skill) => skill.enabled) ?? [];

  return (
    <>
      <PageHeader icon="skills" title="技能" subtitle="已安装技能的清单与启用状态" />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="技能清单来自本机侧车进程，当前宿主没有可用运行时。" />
        {live ? (
          <>
            <PageGrid cols={3}>
              <DataCard title="已安装" icon="skills" subtitle={`${skills.data?.length ?? 0} 个技能`}>
                {skills.loading ? (
                  <LoadingState label="读取技能…" />
                ) : skills.error ? (
                  <ErrorState message={skills.error} onRetry={skills.reload} />
                ) : skills.data && skills.data.length ? (
                  <ul className="rf-skill-list">
                    {skills.data.map((skill) => (
                      <li key={skill.id} className="rf-skill-item">
                        <div className="rf-skill-main">
                          <StatusBadge tone={skill.enabled ? "ok" : "mute"} label={skill.enabled ? "已启用" : "已停用"} dot />
                          <span className="rf-skill-name">{skill.name}</span>
                          <span className="rf-skill-meta">{skill.version} · {skill.publisher}</span>
                        </div>
                        <Button
                          size="sm"
                          icon={skill.enabled ? "lock" : "check"}
                          onClick={() => void toggle(skill)}
                          loading={busy === skill.id}
                        >
                          {skill.enabled ? "停用" : "启用"}
                        </Button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="skills" title="暂无技能" message="在“扩展中心”安装已签名的技能包。" />
                )}
              </DataCard>

              <DataCard title="启用概览" icon="chart" subtitle="当前启用的扩展">
                {enabled.length ? (
                  <ul className="rf-kv-list">
                    {enabled.map((skill) => (
                      <li key={skill.id}><span>{skill.name}</span><strong>{skill.version}</strong></li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="lock" title="暂无启用的技能" message="启用技能后会在运行时加载其能力。" />
                )}
                <div className="rf-card-foot">
                  <Button size="sm" icon="market" onClick={() => navigate("/market")}>扩展中心</Button>
                </div>
              </DataCard>
            </PageGrid>

            <div className="rf-spacer-md" />
            <SectionTitle title="许可与来源" hint="技能均来自已签名的扩展目录" />
            <DataCard title="技能来源" icon="shield">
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
                <EmptyState icon="shield" title="暂无来源信息" message="安装技能后会显示许可与发布者。" />
              )}
            </DataCard>
          </>
        ) : null}
      </PageBody>
    </>
  );
}
