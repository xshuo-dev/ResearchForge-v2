import { useEffect, useState } from "react";

import type { ThesisWork } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { useAsync } from "../../lib/useAsync";
import { setQueryParam, useQueryParam } from "../../lib/router";
import { PageBody, PageHeader, LiveGuard } from "./Page";
import { DataCard, EmptyState, ErrorState, Skeleton, SkeletonText, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, Select } from "../ui/Form";

export default function Literature() {
  const { live, notify, navigate } = useWorkbench();
  const t = useT();
  const seededProject = useQueryParam("project");
  const [projectId, setProjectId] = useState(seededProject);
  const [provider, setProvider] = useState("openalex");
  const [query, setQuery] = useState("");
  const [works, setWorks] = useState<ThesisWork[]>([]);
  const [searched, setSearched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [zoteroText, setZoteroText] = useState("");
  const [zoteroResult, setZoteroResult] = useState("");
  const [grobid, setGrobid] = useState<{ available: boolean; configured: boolean } | null>(null);
  const [queryText, setQueryText] = useState("");
  const [retrievalResult, setRetrievalResult] = useState("");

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

  const importZotero = async () => {
    if (!live || !projectId || !zoteroText.trim()) return;
    try {
      const result = await live.importZotero(projectId, { cslJson: zoteroText });
      const message = t("lit.zotero.result", { imported: result.imported, skipped: result.skipped.length });
      setZoteroResult(message);
      notify({ tone: "ok", title: t("lit.zotero.done"), message });
    } catch (cause) {
      const message = live.errorMessage(cause);
      setZoteroResult(message);
      notify({ tone: "bad", title: t("lit.zotero.failed"), message });
    }
  };

  const checkGrobid = async () => {
    if (!live || !projectId) return;
    try {
      const status = await live.grobidStatus(projectId);
      setGrobid(status);
      notify({
        tone: status.available ? "ok" : "warn",
        title: t("lit.grobid.title"),
        message: status.available ? t("lit.grobid.available") : t("lit.grobid.missing"),
      });
    } catch (cause) {
      notify({ tone: "bad", title: t("lit.grobid.failed"), message: live.errorMessage(cause) });
    }
  };

  const searchRetrieval = async () => {
    if (!live || !projectId || !queryText.trim()) return;
    try {
      const result = await live.searchRetrieval(projectId, { query: queryText, limit: 8 });
      const lines = result.results.map((row) => `${row.chunkKey} · ${row.score.toFixed(3)} · ${row.text}`);
      setRetrievalResult(lines.length ? lines.join("\n") : t("lit.retrieval.empty", { backend: result.backend }));
    } catch (cause) {
      const message = live.errorMessage(cause);
      setRetrievalResult(message);
      notify({ tone: "bad", title: t("lit.retrieval.failed"), message });
    }
  };

  const verify = async (work: ThesisWork) => {
    if (!live || !projectId) return;
    try {
      const result = await live.thesisVerify(projectId, [work], provider);
      const verified = result.works[0];
      setWorks((prev) => prev.map((item) => (item.title === work.title ? { ...item, ...verified } : item)));
      notify({ tone: "ok", title: t("lit.verified"), message: verified.verification });
    } catch (cause) {
      notify({ tone: "bad", title: t("lit.verifyFailed"), message: live.errorMessage(cause) });
    }
  };

  return (
    <>
      <PageHeader icon="literature" title={t("lit.title")} subtitle={t("lit.subtitle")} />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("lit.needRuntime")} message={t("lit.needRuntimeMsg")} />
        {live ? (
          <div className="rf-writing">
            <DataCard title={t("lit.search")} icon="search" subtitle={t("lit.searchSub")}>
              <div className="rf-field-row">
                <Field label={t("lit.project")} required>
                  <Select
                    value={projectId}
                    onChange={(event) => setProjectId(event.target.value)}
                    options={(projects.data ?? []).map((project) => ({ value: project.id, label: project.name }))}
                  />
                </Field>
                <Field label={t("lit.provider")} required>
                  <Input value={provider} onChange={(event) => setProvider(event.target.value)} placeholder="openalex" />
                </Field>
              </div>
              <Field label={t("lit.query")} required hint={t("lit.queryHint")}>
                <div className="rf-search-row">
                  <Input icon="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("lit.queryPh")} />
                  <Button icon="search" variant="primary" onClick={() => void search()} loading={loading} disabled={!projectId || !query.trim()}>{t("lit.search")}</Button>
                </div>
              </Field>
            </DataCard>

            <DataCard title={t("lit.card.title")} icon="literature" subtitle={t("lit.card.subtitle")}>
              <Field label={t("lit.zotero.label")} hint={t("lit.zotero.hint")}>
                <textarea
                  className="rf-input"
                  rows={4}
                  value={zoteroText}
                  onChange={(event) => setZoteroText(event.target.value)}
                  placeholder='[{"type":"article-journal","title":"..."}]'
                />
              </Field>
              <div className="rf-card-foot">
                <Button size="sm" icon="upload" onClick={() => void importZotero()} disabled={!projectId || !zoteroText.trim()}>{t("lit.zotero.import")}</Button>
                <Button size="sm" icon="shield" onClick={() => void checkGrobid()} disabled={!projectId}>{t("lit.grobid.check")}</Button>
                {grobid ? <StatusBadge tone={grobid.available ? "ok" : "warn"} label={grobid.available ? t("lit.grobid.configured") : t("lit.grobid.unconfigured")} /> : null}
              </div>
              {zoteroResult ? <p className="rf-timeline-note">{zoteroResult}</p> : null}
              <Field label={t("lit.retrieval.label")} hint={t("lit.retrieval.hint")}>
                <div className="rf-search-row">
                  <Input icon="search" value={queryText} onChange={(event) => setQueryText(event.target.value)} placeholder={t("lit.retrieval.placeholder")} />
                  <Button size="sm" icon="search" onClick={() => void searchRetrieval()} disabled={!projectId || !queryText.trim()}>{t("lit.retrieval.search")}</Button>
                </div>
              </Field>
              {retrievalResult ? <pre className="rf-code-block">{retrievalResult}</pre> : null}
            </DataCard>

            <DataCard title={t("lit.results")} icon="literature" subtitle={t("lit.resultsCount", { n: works.length })}>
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
                <EmptyState icon="literature" title={t("lit.notSearched")} message={t("lit.notSearchedMsg")} />
              ) : works.length === 0 ? (
                <EmptyState icon="literature" title={t("lit.noMatch")} message={t("lit.noMatchMsg")} />
              ) : (
                <ul className="rf-work-list">
                  {works.map((work, index) => (
                    <li key={`${work.title}-${index}`} className="rf-work-item">
                      <div className="rf-work-main">
                        <strong>{work.title}</strong>
                        <span>{work.authors.join("、") || t("lit.anonymous")} · {work.year ?? t("lit.yearUnknown")}</span>
                        <span className="rf-work-venue">{work.venue} · {work.doi || work.url || t("lit.noIdentifier")}</span>
                      </div>
                      <div className="rf-work-side">
                        <StatusBadge tone={work.verification === "verified" ? "ok" : "warn"} label={work.verification || t("lit.unverified")} />
                        <Button size="sm" icon="shield" onClick={() => void verify(work)} disabled={!projectId}>{t("lit.verify")}</Button>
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
                  {t("lit.registerEvidence")}
                </Button>
                <Button
                  size="sm"
                  icon="thesis"
                  onClick={() => navigate(`/thesis?project=${projectId}`)}
                  disabled={!projectId}
                >
                  {t("lit.writeThesis")}
                </Button>
              </div>
            </DataCard>
          </div>
        ) : null}
      </PageBody>
    </>
  );
}
