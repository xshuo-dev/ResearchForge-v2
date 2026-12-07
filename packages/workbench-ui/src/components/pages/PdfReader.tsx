import { useState } from "react";

import type { PdfPageView } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, LiveGuard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";

export default function PdfReader() {
  const { live } = useWorkbench();
  const [projectId, setProjectId] = useState("");
  const [rel, setRel] = useState("");
  const [view, setView] = useState<PdfPageView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const projects = useAsync(() => (live ? live.listProjects() : Promise.resolve([])), [Boolean(live)]);

  const load = async () => {
    if (!live || !projectId || !rel.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const result = await live.projectPdf(projectId, rel.trim());
      setView(result);
    } catch (cause) {
      setError(live.errorMessage(cause));
      setView(null);
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <PageHeader icon="pdf" title="PDF 阅读" subtitle="解析项目 PDF，抽取页面锚点与段落" />
      <PageBody>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="PDF 解析依赖本机侧车进程，当前宿主没有可用运行时。" />
        {live ? (
          <div className="rf-writing">
            <DataCard title="打开 PDF" icon="pdf" subtitle="选择项目并输入工作区内的 PDF 路径">
              <div className="rf-field-row">
                <Field label="项目" required>
                  <Select
                    value={projectId}
                    onChange={(event) => setProjectId(event.target.value)}
                    options={(projects.data ?? []).map((project) => ({ value: project.id, label: project.name }))}
                  />
                </Field>
                <Field label="PDF 路径" required hint="相对项目工作区的路径，例如 papers/intro.pdf">
                  <Input icon="file" value={rel} onChange={(event) => setRel(event.target.value)} placeholder="papers/intro.pdf" />
                </Field>
              </div>
              <div className="rf-form-actions">
                <Button icon="pdf" variant="primary" onClick={() => void load()} loading={loading} disabled={!projectId || !rel.trim()}>解析</Button>
              </div>
            </DataCard>

            <DataCard title="解析结果" icon="eye" subtitle="页面、锚点与可引用段落">
              {loading ? (
                <LoadingState label="解析中…" />
              ) : error ? (
                <ErrorState message={error} onRetry={() => void load()} />
              ) : !view ? (
                <EmptyState icon="pdf" title="尚未解析" message="输入 PDF 路径后开始解析。" />
              ) : (
                <>
                  <div className="rf-result-meta">
                    <StatusBadge tone="accent" label={`${view.pages} 页`} dot />
                    <span>{view.anchors.length} 个锚点</span>
                    <span>{view.paragraphs.length} 段</span>
                  </div>
                  {view.notes.length ? (
                    <ul className="rf-note-list">
                      {view.notes.map((note, index) => (
                        <li key={index}>{note}</li>
                      ))}
                    </ul>
                  ) : null}
                  <SectionTitle title="锚点" />
                  {view.anchors.length === 0 ? (
                    <p className="rf-hint">未抽取到可定位锚点。</p>
                  ) : (
                    <ul className="rf-anchor-list">
                      {view.anchors.map((anchor, index) => (
                        <li key={index} className="rf-anchor-item">
                          <span className="rf-anchor-page">P{anchor.page}</span>
                          <span className="rf-anchor-text">{anchor.text}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                  <div className="rf-spacer-sm" />
                  <SectionTitle title="段落" />
                  <ul className="rf-para-list">
                    {view.paragraphs.map((paragraph, index) => (
                      <li key={index}>
                        <span className="rf-para-page">P{paragraph.page}</span>
                        <span>{paragraph.text}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </DataCard>
          </div>
        ) : null}
      </PageBody>
    </>
  );
}
