import { useEffect, useState } from "react";

import type { ThesisWork } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { setQueryParam, useQueryParam } from "../../lib/router";
import { PageBody, PageHeader, LiveGuard } from "./Page";
import { DataCard, EmptyState, ErrorState, Skeleton, SkeletonText, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";

export default function Literature() {
  const { live, notify, navigate } = useWorkbench();
  const seededProject = useQueryParam("project");
  const [projectId, setProjectId] = useState(seededProject);
  const [provider, setProvider] = useState("openalex");
  const [query, setQuery] = useState("");
  const [works, setWorks] = useState<ThesisWork[]>([]);
  const [searched, setSearched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Keep the URL shareable: selecting a project is reflected in ?project=.
  useEffect(() => setQueryParam("project", projectId), [projectId]);

  const projects = useAsync(() => (live ? live.listProjects() : Promise.resolve([])), [Boolean(live)]);

  const search = async () => {
    if (!live || !projectId || !query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const result = await live.thesisSearch(projectId, query.trim(), provider);
      setWorks(result.works);
      setSearched(true);
    } catch (cause) {
      setError(live.errorMessage(cause));
      setWorks([]);
    } finally {
      setLoading(false);
    }
  };

  const verify = async (work: ThesisWork) => {
    if (!live || !projectId) return;
    try {
      const result = await live.thesisVerify(projectId, [work], provider);
      const verified = result.works[0];
      setWorks((prev) => prev.map((item) => (item.title === work.title ? { ...item, ...verified } : item)));
      notify({ tone: "ok", title: "已核验", message: verified.verification });
    } catch (cause) {
      notify({ tone: "bad", title: "核验失败", message: live.errorMessage(cause) });
    }
  };

  return (
    <>
      <PageHeader icon="literature" title="文献" subtitle="检索、核验并管理论文参考文献" />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="文献检索与核验依赖本机侧车进程，当前宿主没有可用运行时。" />
        {live ? (
          <div className="rf-writing">
            <DataCard title="检索" icon="search" subtitle="从学术数据源检索文献并核验元数据">
              <div className="rf-field-row">
                <Field label="项目" required>
                  <Select
                    value={projectId}
                    onChange={(event) => setProjectId(event.target.value)}
                    options={(projects.data ?? []).map((project) => ({ value: project.id, label: project.name }))}
                  />
                </Field>
                <Field label="数据源" required>
                  <Input value={provider} onChange={(event) => setProvider(event.target.value)} placeholder="openalex" />
                </Field>
              </div>
              <Field label="检索词" required hint="支持标题、作者、关键词等学术检索。">
                <div className="rf-search-row">
                  <Input icon="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="例如：knowledge graph education" />
                  <Button icon="search" variant="primary" onClick={() => void search()} loading={loading} disabled={!projectId || !query.trim()}>检索</Button>
                </div>
              </Field>
            </DataCard>

            <DataCard title="检索结果" icon="literature" subtitle={`${works.length} 条记录`}>
              {loading ? (
                <div className="rf-skeleton-stack" aria-hidden="true">
                  {Array.from({ length: 4 }).map((_, index) => (
                    <div key={index} className="rf-skeleton-card">
                      <Skeleton variant="title" />
                      <SkeletonText lines={2} />
                    </div>
                  ))}
                </div>
              ) : error ? (
                <ErrorState message={error} onRetry={() => void search()} />
              ) : !searched ? (
                <EmptyState icon="literature" title="尚未检索" message="输入检索词后开始查找文献。" />
              ) : works.length === 0 ? (
                <EmptyState icon="literature" title="没有匹配文献" message="尝试更换检索词或数据源。" />
              ) : (
                <ul className="rf-work-list">
                  {works.map((work, index) => (
                    <li key={`${work.title}-${index}`} className="rf-work-item">
                      <div className="rf-work-main">
                        <strong>{work.title}</strong>
                        <span>{work.authors.join("、") || "佚名"} · {work.year ?? "年份未知"}</span>
                        <span className="rf-work-venue">{work.venue} · {work.doi || work.url || "无标识"}</span>
                      </div>
                      <div className="rf-work-side">
                        <StatusBadge tone={work.verification === "verified" ? "ok" : "warn"} label={work.verification || "未核验"} />
                        <Button size="sm" icon="shield" onClick={() => void verify(work)} disabled={!projectId}>核验</Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
              <div className="rf-card-foot">
                <Button
                  size="sm"
                  icon="evidence"
                  onClick={() => navigate(`/evidence?project=${projectId}`)}
                  disabled={!projectId}
                >
                  去登记证据
                </Button>
                <Button
                  size="sm"
                  icon="thesis"
                  onClick={() => navigate(`/thesis?project=${projectId}`)}
                  disabled={!projectId}
                >
                  去写论文
                </Button>
              </div>
            </DataCard>
          </div>
        ) : null}
      </PageBody>
    </>
  );
}
