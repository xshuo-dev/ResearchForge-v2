import { useEffect, useState } from "react";

import type { ThesisWritingResult, ThesisWorkspace } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { setQueryParam, useQueryParam } from "../../lib/router";
import { PageBody, PageHeader, LiveGuard } from "./Page";
import { DataCard, EmptyState, ErrorState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Select } from "../ui/Form";
import { Tabs } from "../ui/Nav";

const MODES = [
  { value: "draft", label: "起草" },
  { value: "rewrite", label: "改写" },
  { value: "expand", label: "扩写" },
  { value: "polish", label: "润色" },
];

export default function Writing() {
  const { live, notify, navigate } = useWorkbench();
  const seededProject = useQueryParam("project");
  const [projectId, setProjectId] = useState(seededProject);
  const [chapterId, setChapterId] = useState("");
  const [mode, setMode] = useState("draft");
  const [requirement, setRequirement] = useState("");
  const [tab, setTab] = useState("compose");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ThesisWritingResult | null>(null);

  // Keep the URL shareable: selecting a project is reflected in ?project=.
  useEffect(() => setQueryParam("project", projectId), [projectId]);

  const projects = useAsync(() => (live ? live.listProjects() : Promise.resolve([])), [Boolean(live)]);
  const thesis = useAsync(
    () => (projectId && live ? live.loadThesis(projectId) : Promise.resolve<ThesisWorkspace | null>(null)),
    [projectId, Boolean(live)],
  );

  useEffect(() => {
    if (thesis.data?.chapters.length && !chapterId) setChapterId(thesis.data.chapters[0].chapterId);
  }, [thesis.data, chapterId]);

  const chapters = thesis.data?.chapters ?? [];

  const run = async (save: boolean) => {
    if (!live || !projectId || !chapterId || !requirement.trim()) return;
    setBusy(true);
    setResult(null);
    try {
      const output = await live.thesisWriteChapter(projectId, chapterId, {
        requirement: requirement.trim(),
        mode: mode as "draft" | "rewrite" | "expand" | "polish",
        useLiterature: true,
        save,
      });
      setResult(output);
      setTab("result");
      if (save) {
        thesis.reload();
        notify({ tone: "ok", title: "已保存到章节", message: `版本 ${output.version ?? "—"}` });
      } else {
        notify({ tone: "info", title: "AI 已生成", message: `${output.totalTokens} tokens · ${output.elapsedMs}ms` });
      }
    } catch (cause) {
      notify({ tone: "bad", title: "生成失败", message: live.errorMessage(cause) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader icon="writing" title="AI 写作" subtitle="AI 起草、改写、扩写与润色，输出需人工审阅后保存" />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="AI 写作调用本机模型提供方，当前宿主没有可用运行时。" />
        {live ? (
          <div className="rf-writing">
            <DataCard title="写作配置" icon="writing" subtitle="选择项目与章节，描述写作要求">
              <div className="rf-field-row">
                <Field label="项目" required>
                  <Select
                    value={projectId}
                    onChange={(event) => {
                      setProjectId(event.target.value);
                      setChapterId("");
                      setResult(null);
                    }}
                    options={(projects.data ?? []).map((project) => ({ value: project.id, label: project.name }))}
                  />
                </Field>
                <Field label="章节" required>
                  <Select
                    value={chapterId}
                    onChange={(event) => {
                      setChapterId(event.target.value);
                      setResult(null);
                    }}
                    options={chapters.map((chapter) => ({ value: chapter.chapterId, label: chapter.title }))}
                  />
                </Field>
              </div>
              <Field label="写作模式" required>
                <Select value={mode} onChange={(event) => setMode(event.target.value)} options={MODES} />
              </Field>
              <Field label="写作要求" required hint="AI 会据此生成或修改章节内容，请明确主题、结构与篇幅。">
                <textarea
                  className="rf-textarea"
                  rows={4}
                  value={requirement}
                  onChange={(event) => setRequirement(event.target.value)}
                  placeholder="例如：围绕知识图谱在教育中的应用，撰写 1200 字的引言，含研究背景与问题陈述。"
                />
              </Field>
              <div className="rf-form-actions">
                <Button icon="spark" onClick={() => void run(false)} disabled={busy || !projectId || !chapterId || !requirement.trim()}>生成预览</Button>
                <Button variant="primary" icon="save" onClick={() => void run(true)} disabled={busy || !projectId || !chapterId || !requirement.trim()} loading={busy}>应用并保存</Button>
              </div>
            </DataCard>

            <DataCard
              title="写作输出"
              icon="eye"
              subtitle="AI 生成内容未经人工确认不会写入章节"
              actions={
                <Tabs
                  items={[
                    { id: "compose", label: "撰写" },
                    { id: "result", label: "输出" },
                  ]}
                  value={tab}
                  onChange={setTab}
                />
              }
            >
              {tab === "compose" ? (
                <>
                  {projects.error && <ErrorState message={projects.error} onRetry={projects.reload} />}
                  {thesis.error && <ErrorState message={thesis.error} onRetry={thesis.reload} />}
                  {projectId && !thesis.loading && chapters.length === 0 ? (
                    <EmptyState
                      icon="thesis"
                      title="该章节结构尚未创建"
                      message="先到论文工作台生成大纲与章节，再回到这里写作。"
                      action={<Button icon="thesis" onClick={() => navigate(`/thesis?project=${projectId}`)}>打开论文工作台</Button>}
                    />
                  ) : (
                    <p className="rf-hint">填写写作要求后点击“生成预览”，结果会显示在“输出”页，确认后再保存。</p>
                  )}
                </>
              ) : !result ? (
                <EmptyState icon="writing" title="暂无输出" message="生成后在此查看 AI 文本。" />
              ) : (
                <>
                  <div className="rf-result-meta">
                    <StatusBadge tone="info" label={result.mode} dot />
                    <span>{result.provider} · {result.model}</span>
                    <span>{result.totalTokens} tokens</span>
                    {result.saved ? <StatusBadge tone="ok" label="已保存" /> : <StatusBadge tone="warn" label="未保存" />}
                  </div>
                  <pre className="rf-result-text">{result.text}</pre>
                </>
              )}
            </DataCard>
          </div>
        ) : null}
      </PageBody>
    </>
  );
}



