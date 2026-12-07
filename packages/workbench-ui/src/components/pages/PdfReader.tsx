import { useState } from "react";

import type { PdfPageView } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, LiveGuard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";

export default function PdfReader() {
  const { live } = useWorkbench();
  const t = useT();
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
      <PageHeader icon="pdf" title={t("pdf.title")} subtitle={t("pdf.subtitle")} />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("pdf.needRuntime")} message={t("pdf.needRuntimeMsg")} />
        {live ? (
          <div className="rf-writing">
            <DataCard title={t("pdf.open")} icon="pdf" subtitle={t("pdf.openSub")}>
              <div className="rf-field-row">
                <Field label={t("pdf.project")} required>
                  <Select
                    value={projectId}
                    onChange={(event) => setProjectId(event.target.value)}
                    options={(projects.data ?? []).map((project) => ({ value: project.id, label: project.name }))}
                  />
                </Field>
                <Field label={t("pdf.path")} required hint={t("pdf.pathHint")}>
                  <Input icon="file" value={rel} onChange={(event) => setRel(event.target.value)} placeholder="papers/intro.pdf" />
                </Field>
              </div>
              <div className="rf-form-actions">
                <Button icon="pdf" variant="primary" onClick={() => void load()} loading={loading} disabled={!projectId || !rel.trim()}>{t("pdf.parse")}</Button>
              </div>
            </DataCard>

            <DataCard title={t("pdf.results")} icon="eye" subtitle={t("pdf.resultsSub")}>
              {loading ? (
                <LoadingState label={t("pdf.parsing")} />
              ) : error ? (
                <ErrorState message={error} onRetry={() => void load()} />
              ) : !view ? (
                <EmptyState icon="pdf" title={t("pdf.notParsed")} message={t("pdf.notParsedMsg")} />
              ) : (
                <>
                  <div className="rf-result-meta">
                    <StatusBadge tone="accent" label={t("pdf.pages", { n: view.pages })} dot />
                    <span>{t("pdf.anchors", { n: view.anchors.length })}</span>
                    <span>{t("pdf.paragraphs", { n: view.paragraphs.length })}</span>
                  </div>
                  {view.notes.length ? (
                    <ul className="rf-note-list">
                      {view.notes.map((note, index) => (
                        <li key={index}>{note}</li>
                      ))}
                    </ul>
                  ) : null}
                  <SectionTitle title={t("pdf.anchorTitle")} />
                  {view.anchors.length === 0 ? (
                    <p className="rf-hint">{t("pdf.noAnchors")}</p>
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
                  <SectionTitle title={t("pdf.paragraphTitle")} />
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
