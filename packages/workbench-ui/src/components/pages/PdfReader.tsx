import { useMemo, useState } from "react";

import type { PdfPageView, PdfSourceFile } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { useAsync } from "../../lib/useAsync";
import { PageBody } from "./Page";
import { PdfPageCanvas } from "../PdfPageCanvas";
import { PdfContinuousView } from "../PdfContinuousView";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Icon } from "../../lib/icons";
import { Input, Select } from "../ui/Form";

type Paragraph = PdfPageView["paragraphs"][number];

type ReadingState = {
  state: "idle" | "loading" | "error";
  error: string;
  source: string;
  summary: string;
  keyPoints: string[];
};

const EMPTY_READING: ReadingState = { state: "idle", error: "", source: "", summary: "", keyPoints: [] };

export default function PdfReader() {
  const { live, notify } = useWorkbench();
  const t = useT();

  const [projectId, setProjectId] = useState("");
  const [rel, setRel] = useState("");
  const [view, setView] = useState<PdfPageView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activePage, setActivePage] = useState<number | null>(null);
  const [selected, setSelected] = useState<{ index: number; paragraph: Paragraph } | null>(null);
  const [summary, setSummary] = useState<Record<string, unknown> | null>(null);
  const [summaryState, setSummaryState] = useState<"idle" | "loading" | "error">("idle");
  const [summaryError, setSummaryError] = useState("");
  const [registeredItemId, setRegisteredItemId] = useState("");
  const [reading, setReading] = useState<ReadingState>(EMPTY_READING);
  const [source, setSource] = useState<PdfSourceFile | null>(null);
  const [sourceError, setSourceError] = useState("");
  const [docPages, setDocPages] = useState(0);
  const [mode, setMode] = useState<"flow" | "page" | "text">("flow");
  const [zoom, setZoom] = useState(1.15);

  const projects = useAsync(() => (live ? live.listProjects() : Promise.resolve([])), [Boolean(live)]);

  const load = async () => {
    if (!live || !projectId || !rel.trim()) return;
    setLoading(true);
    setError(null);
    setSummary(null);
    setSelected(null);
    setRegisteredItemId("");
    setReading(EMPTY_READING);
    setSource(null);
    setSourceError("");
    try {
      const result = await live.projectPdf(projectId, rel.trim());
      setView(result);
      setActivePage(result.paragraphs[0]?.page ?? null);
      setDocPages(result.pages);
      // The page view needs the real bytes. A failure here must not hide the parsed
      // text, so it is reported separately and only disables the 版面 tab.
      try {
        setSource(await live.projectPdfBytes(projectId, rel.trim()));
      } catch (cause) {
        setSource(null);
        setSourceError(live.errorMessage(cause));
      }
    } catch (cause) {
      setError(live.errorMessage(cause));
      setView(null);
    } finally {
      setLoading(false);
    }
  };

  const summarize = async () => {
    if (!live || !projectId || !rel.trim()) return;
    setSummaryState("loading");
    setSummaryError("");
    try {
      const result = await live.executeCapability("literature_summarize", {
        projectId,
        filePath: rel.trim(),
      });
      setSummary((result.result ?? result) as Record<string, unknown>);
      setSummaryState("idle");
    } catch (cause) {
      setSummaryError(live.errorMessage(cause));
      setSummaryState("error");
    }
  };

  /** Register the parsed PDF as a literature collection item so it has a real
   *  itemId; without it the reading agent has nothing legitimate to bind to. */
  const registerLiterature = async (): Promise<string> => {
    if (!live || !projectId || !view) return "";
    const payload = {
      title: String(summary?.title || rel.trim().split("/").pop() || "PDF document"),
      authors: [] as string[],
      url: rel.trim(),
      tags: ["pdf"],
      sourceId: "pdf-reader",
    };
    // collect=false means nothing was stored; create the item explicitly by
    // collecting with the parsed metadata via the existing collect endpoint.
    const collected = await fetch(`/v1/projects/${encodeURIComponent(projectId)}/collect`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        title: payload.title,
        authors: payload.authors,
        url: payload.url,
        sourceId: payload.sourceId,
        tags: payload.tags,
      }),
    });
    if (!collected.ok) {
      throw new Error(`could not register the PDF as a literature item (${collected.status})`);
    }
    const data = (await collected.json()) as { item?: { item_id?: string; itemId?: string } };
    const itemId = String(data.item?.item_id || data.item?.itemId || "");
    return itemId;
  };

  const explainSelected = async () => {
    if (!live || !projectId || !view || !selected) return;
    setReading({ state: "loading", error: "", source: "", summary: "", keyPoints: [] });
    try {
      let itemId = registeredItemId;
      if (!itemId) {
        itemId = await registerLiterature();
        if (!itemId) throw new Error("the PDF could not be registered as a literature item");
        setRegisteredItemId(itemId);
      }
      const text = selected.paragraph.text;
      const reading = await live.readLiterature(projectId, itemId, { text });
      setReading({
        state: "idle",
        error: "",
        source: String((reading as unknown as { source?: string }).source ?? "rule"),
        summary: String((reading as unknown as { summary?: string }).summary ?? ""),
        keyPoints: Array.isArray((reading as unknown as { keyPoints?: unknown }).keyPoints)
          ? ((reading as unknown as { keyPoints: string[] }).keyPoints ?? []).map(String)
          : [],
      });
    } catch (cause) {
      const message = live.errorMessage(cause);
      setReading({ state: "error", error: message, source: "", summary: "", keyPoints: [] });
      notify({ tone: "bad", title: t("pdf.explainFailed"), message });
    }
  };

  const copySelected = async () => {
    if (!selected) return;
    try {
      await navigator.clipboard.writeText(selected.paragraph.text);
      notify({ tone: "ok", title: t("pdf.copied") });
    } catch {
      notify({ tone: "warn", title: t("pdf.copyFailed") });
    }
  };

  const pages = useMemo(() => {
    if (!view) return [] as number[];
    const set = new Set<number>();
    view.paragraphs.forEach((p) => set.add(p.page));
    view.anchors.forEach((a) => set.add(a.page));
    return [...set].sort((a, b) => a - b);
  }, [view]);

  const visibleParagraphs = useMemo(() => {
    if (!view) return [] as { index: number; paragraph: Paragraph }[];
    return view.paragraphs
      .map((paragraph, index) => ({ index, paragraph }))
      .filter((item) => (activePage == null ? true : item.paragraph.page === activePage));
  }, [view, activePage]);

  const summaryRows = useMemo(() => {
    if (!summary) return [] as { key: string; value: string }[];
    return Object.entries(summary)
      .filter(([, value]) => typeof value === "string" || typeof value === "number")
      .map(([key, value]) => ({ key, value: String(value).trim() }))
      .filter((row) => row.value.length > 0);
  }, [summary]);

  const docPane = () => {
    if (!live) {
      return (
        <div className="rf-read-empty">
          <EmptyState icon="pdf" title={t("pdf.needRuntime")} message={t("pdf.needRuntimeMsg")} />
        </div>
      );
    }
    if (loading) return <LoadingState label={t("pdf.parsing")} />;
    if (error) return <ErrorState message={error} onRetry={() => void load()} />;
    if (!view) {
      return (
        <div className="rf-read-empty">
          <EmptyState icon="pdf" title={t("pdf.notParsed")} message={t("pdf.notParsedMsg")} />
        </div>
      );
    }
    if (mode === "flow") {
      if (!source) {
        return (
          <div className="rf-read-empty">
            <p className="rf-read-note">{sourceError || t("pdf.noPageBytes")}</p>
          </div>
        );
      }
      return (
        <PdfContinuousView
          dataBase64={source.dataBase64}
          page={activePage ?? 1}
          zoom={zoom}
          onPages={setDocPages}
          onPageChange={setActivePage}
        />
      );
    }
    if (mode === "page") {
      if (!source) {
        return (
          <div className="rf-read-empty">
            <p className="rf-read-note">{sourceError || t("pdf.noPageBytes")}</p>
          </div>
        );
      }
      return (
        <PdfPageCanvas
          dataBase64={source.dataBase64}
          page={activePage ?? 1}
          scale={zoom}
          onPages={setDocPages}
        />
      );
    }
    if (visibleParagraphs.length === 0) return <p className="rf-read-note">{t("pdf.noParagraphs")}</p>;
    return visibleParagraphs.map(({ index, paragraph }) => (
      <button
        key={index}
        type="button"
        className={`rf-read-para ${selected?.index === index ? "is-selected" : ""}`}
        onClick={() => setSelected({ index, paragraph })}
      >
        <span className="rf-read-para-page">P{paragraph.page}</span>
        <span className="rf-read-para-text">{paragraph.text}</span>
      </button>
    ));
  };

  const docTools = () => {
    if (!view) return null;
    const total = docPages || view.pages;
    const current = activePage ?? 1;
    const go = (next: number) => setActivePage(Math.min(Math.max(1, next), total || 1));
    const step = (delta: number) =>
      setZoom((value) => Math.min(2.6, Math.max(0.6, Number((value + delta).toFixed(2)))));
    return (
      <div className="rf-read-tools">
        <div className="rf-read-modes" role="group" aria-label={t("pdf.title")}>
          <button
            type="button"
            className={mode === "flow" ? "is-active" : ""}
            aria-pressed={mode === "flow"}
            onClick={() => setMode("flow")}
            disabled={!source}
          >
            {t("pdf.viewFlow")}
          </button>
          <button
            type="button"
            className={mode === "page" ? "is-active" : ""}
            aria-pressed={mode === "page"}
            onClick={() => setMode("page")}
            disabled={!source}
          >
            {t("pdf.viewPage")}
          </button>
          <button
            type="button"
            className={mode === "text" ? "is-active" : ""}
            aria-pressed={mode === "text"}
            onClick={() => setMode("text")}
          >
            {t("pdf.viewText")}
          </button>
        </div>
        {mode !== "text" && source ? (
          <div className="rf-read-pager">
            <button
              type="button"
              className="rf-read-tool"
              aria-label={t("pdf.prevPage")}
              onClick={() => go(current - 1)}
              disabled={current <= 1}
            >
              <Icon name="chevronLeft" size={13} />
            </button>
            <span className="rf-read-cite">{t("pdf.pageOf", { page: current, total: total || "?" })}</span>
            <button
              type="button"
              className="rf-read-tool"
              aria-label={t("pdf.nextPage")}
              onClick={() => go(current + 1)}
              disabled={total > 0 && current >= total}
            >
              <Icon name="chevronRight" size={13} />
            </button>
            <button
              type="button"
              className="rf-read-tool"
              aria-label={t("pdf.zoomOut")}
              onClick={() => step(-0.15)}
              disabled={zoom <= 0.6}
            >
              −
            </button>
            <span className="rf-read-cite">{Math.round(zoom * 100)}%</span>
            <button
              type="button"
              className="rf-read-tool"
              aria-label={t("pdf.zoomIn")}
              onClick={() => step(0.15)}
              disabled={zoom >= 2.6}
            >
              +
            </button>
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <PageBody padded={false}>
      <div className="rf-read">
        <div className="rf-read-bar">
          <Select
            value={projectId}
            aria-label={t("pdf.project")}
            onChange={(event) => setProjectId(event.target.value)}
            options={[
              { value: "", label: t("pdf.project") },
              ...(projects.data ?? []).map((p) => ({ value: p.id, label: p.name })),
            ]}
          />
          <Input icon="file" value={rel} onChange={(event) => setRel(event.target.value)} placeholder="papers/intro.pdf" aria-label={t("pdf.pathLabel")} />
          <Button icon="pdf" variant="primary" onClick={() => void load()} loading={loading} disabled={!live || !projectId || !rel.trim()}>
            {t("pdf.parse")}
          </Button>
          <Button icon="list" onClick={() => void summarize()} loading={summaryState === "loading"} disabled={!live || !projectId || !rel.trim()}>
            {t("pdf.summary")}
          </Button>
        </div>

        <div className="rf-read-body">
          <nav className="rf-read-pages">
            {view ? (
              <>
                <div className="rf-read-meta">
                  <StatusBadge tone="accent" label={t("pdf.pages", { n: view.pages })} dot />
                  <span>{t("pdf.anchors", { n: view.anchors.length })}</span>
                  <span>{t("pdf.paragraphs", { n: view.paragraphs.length })}</span>
                </div>
                <div className="rf-read-page-list">
                  {pages.map((page) => (
                    <button
                      key={page}
                      type="button"
                      className={`rf-read-page ${activePage === page ? "is-active" : ""}`}
                      onClick={() => setActivePage(page)}
                    >
                      P{page}
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <p className="rf-read-note">—</p>
            )}
          </nav>

          <main className="rf-read-doc">
            {docTools()}
            <div className="rf-read-doc-body">{docPane()}</div>
          </main>

          <aside className="rf-read-side">
            <DataCard title={t("pdf.selected")} icon="eye" padded={false}>
              {selected ? (
                <div className="rf-read-selection">
                  <p>{selected.paragraph.text}</p>
                  <div className="rf-read-side-actions">
                    <Button size="sm" icon="copy" onClick={() => void copySelected()}>
                      {t("pdf.copy")}
                    </Button>
                    <span className="rf-read-cite">P{selected.paragraph.page}</span>
                  </div>
                  <div className="rf-read-side-actions">
                    <Button
                      size="sm"
                      icon="spark"
                      variant="primary"
                      onClick={() => void explainSelected()}
                      loading={reading.state === "loading"}
                      disabled={!live || !projectId}
                    >
                      {t("pdf.explain")}
                    </Button>
                    <span className="rf-read-cite">{t("pdf.explainHint")}</span>
                  </div>
                  {reading.state === "error" ? <p className="rf-read-note rf-read-error">{reading.error}</p> : null}
                  {reading.summary ? (
                    <div className="rf-read-explain">
                      <span className="rf-read-cite">
                        {t("pdf.explainSource")} {reading.source}
                      </span>
                      <p>{reading.summary}</p>
                      {reading.keyPoints.length ? (
                        <ul>
                          {reading.keyPoints.map((point, index) => (
                            <li key={index}>{point}</li>
                          ))}
                        </ul>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ) : (
                <p className="rf-read-note">{view ? t("pdf.noSelection") : t("pdf.noSelectionEmpty")}</p>
              )}
            </DataCard>

            <DataCard title={t("pdf.anchorTitle")} icon="branch" padded={false}>
              {!view || view.anchors.length === 0 ? (
                <p className="rf-read-note">{t("pdf.noAnchors")}</p>
              ) : (
                <ul className="rf-read-anchors">
                  {view.anchors.map((anchor, index) => (
                    <li key={index}>
                      <button type="button" onClick={() => setActivePage(anchor.page)}>
                        <span className="rf-read-para-page">P{anchor.page}</span>
                        <span>{anchor.text}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </DataCard>

            <DataCard title={t("pdf.summary")} icon="list" padded={false}>
              {summaryState === "error" ? (
                <p className="rf-read-note rf-read-error">{summaryError}</p>
              ) : summaryRows.length === 0 ? (
                <p className="rf-read-note">{t("pdf.summaryEmpty")}</p>
              ) : (
                <dl className="rf-read-summary">
                  {summaryRows.map((row) => (
                    <div key={row.key}>
                      <dt>{row.key}</dt>
                      <dd>{row.value}</dd>
                    </div>
                  ))}
                </dl>
              )}
            </DataCard>

            {view && view.notes.length ? (
              <DataCard title={t("pdf.notes")} icon="info" padded={false}>
                <ul className="rf-read-notes">
                  {view.notes.map((note, index) => (
                    <li key={index}>{note}</li>
                  ))}
                </ul>
              </DataCard>
            ) : null}
          </aside>
        </div>
      </div>
    </PageBody>
  );
}
