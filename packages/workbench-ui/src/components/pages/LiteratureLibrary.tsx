import { useState } from "react";

import type {
  LiteratureDocument,
  LiteratureNote,
  LiteratureReading,
  LiteratureWork,
} from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { useT, tStatic } from "../../lib/i18n";
import { EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, SearchBar } from "../ui/Form";
import { CitationNetwork, type CitationEdge, type CitationNode } from "../ui/CitationNetwork";

const TRUST_TONE: Record<string, "ok" | "warn" | "bad" | "info" | "mute" | "accent"> = {
  peer_reviewed: "ok",
  repository: "info",
  preprint: "warn",
  unknown: "mute",
};

/** LiteratureWork has no relation fields, so edges are derived from shared keywords. */
function citationEdges(works: LiteratureWork[]): CitationEdge[] {
  const edges: { from: string; to: string; shared: number }[] = [];
  for (let i = 0; i < works.length; i += 1) {
    for (let j = i + 1; j < works.length; j += 1) {
      const shared = works[i].keywords.filter((keyword) => works[j].keywords.includes(keyword));
      if (shared.length > 0) edges.push({ from: works[i].itemId, to: works[j].itemId, shared: shared.length });
    }
  }
  return edges
    .sort((a, b) => b.shared - a.shared)
    .slice(0, 24)
    .map(({ from, to }) => ({ from, to }));
}

export default function LiteratureLibrary({
  projectId,
  onMutated,
}: {
  projectId: string;
  onMutated: () => void;
}) {
  const { live, notify } = useWorkbench();
  const t = useT();
  const [query, setQuery] = useState("");
  const [collectDoi, setCollectDoi] = useState("");
  const [selected, setSelected] = useState<LiteratureWork | null>(null);
  const [noteBody, setNoteBody] = useState("");
  const [reading, setReading] = useState<LiteratureReading | null>(null);
  const [readingBusy, setReadingBusy] = useState(false);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [docPreview, setDocPreview] = useState<LiteratureDocument | null>(null);

  const works = useAsync(
    () => (projectId && live ? live.listLiteratureWorks(projectId) : Promise.resolve<LiteratureWork[]>([])),
    [projectId, Boolean(live)],
  );
  const notes = useAsync(
    () => (selected && live ? live.listLiteratureNotes(projectId, selected.itemId) : Promise.resolve<LiteratureNote[]>([])),
    [projectId, selected?.itemId, Boolean(live)],
  );

  const runSearch = async () => {
    if (!live || !query.trim()) return;
    try {
      const result = await live.searchLiterature(projectId, { query: query.trim(), collect: true });
      const hits = (result.search as { works?: LiteratureWork[] }).works ?? [];
      notify({ tone: "ok", title: t("lit.searchDone"), message: t("lit.searchDoneNote", { count: hits.length }) });
      works.reload();
    } catch (cause) {
      notify({ tone: "bad", title: t("lit.searchFailed"), message: live.errorMessage(cause) });
    }
  };

  const collectByDoi = async () => {
    if (!live || !collectDoi.trim()) return;
    try {
      const result = await live.fetchLiteratureByDoi(projectId, { doi: collectDoi.trim(), collect: true });
      const hits = (result.fetch as { works?: LiteratureWork[] }).works ?? [];
      notify({ tone: "ok", title: t("lit.doiDone"), message: t("lit.doiDoneNote", { count: hits.length }) });
      works.reload();
    } catch (cause) {
      notify({ tone: "bad", title: t("lit.doiFailed"), message: live.errorMessage(cause) });
    }
  };

  const addNote = async () => {
    if (!live || !selected || !noteBody.trim()) return;
    try {
      await live.addLiteratureNote(projectId, selected.itemId, { body: noteBody.trim(), kind: "note" });
      setNoteBody("");
      notes.reload();
    } catch (cause) {
      notify({ tone: "bad", title: t("lit.noteSavedFailed"), message: live.errorMessage(cause) });
    }
  };

  const runReading = async () => {
    if (!live || !selected) return;
    setReadingBusy(true);
    try {
      const result = await live.readLiterature(projectId, selected.itemId, { text: "" });
      setReading(result);
      notify({ tone: "ok", title: t("lit.readingDone"), message: t("lit.readingDoneNote", { count: result.fields.length, source: result.source }) });
    } catch (cause) {
      notify({ tone: "bad", title: t("lit.readingFailed"), message: live.errorMessage(cause) });
    } finally {
      setReadingBusy(false);
    }
  };

  const onUpload = async (files: FileList | null) => {
    if (!live || !files || files.length === 0) return;
    setUploadBusy(true);
    try {
      const docs: LiteratureDocument[] = [];
      for (const file of Array.from(files)) {
        const kind = file.name.toLowerCase().endsWith(".docx") ? "docx" : "pdf";
        const data = await fileToBase64(file);
        const doc = await live.uploadLiteratureDocument(projectId, {
          kind,
          filename: file.name,
          data,
        });
        docs.push(doc);
        if (!docPreview) setDocPreview(doc);
      }
      works.reload();
      notify({ tone: "ok", title: t("lit.docImported"), message: t("lit.docImportedNote") });
    } catch (cause) {
      notify({ tone: "bad", title: t("lit.docImportFailed"), message: live.errorMessage(cause) });
    } finally {
      setUploadBusy(false);
      onMutated();
    }
  };

  const filtered = works.data?.filter((work) => (query ? work.title.toLowerCase().includes(query.toLowerCase()) : true)) ?? [];

  const citationNodes: CitationNode[] = (works.data ?? []).map((work) => ({
    id: work.itemId,
    label: work.title || t("lit.noTitle"),
    tone: TRUST_TONE[work.sourceTrust] ?? "mute",
  }));
  const citationEdgeList = citationEdges(works.data ?? []);

  return (
    <section className="rf-section">
      <h4 className="rf-section-title">{t("lit.libraryTitle", { count: works.data?.length ?? 0 })}</h4>

      <div className="rf-literature-toolbar">
        <SearchBar value={query} onChange={setQuery} onSearch={() => void runSearch()} placeholder={t("lit.searchPlaceholder")} />
        <Button variant="primary" icon="search" onClick={() => void runSearch()}>{t("lit.searchAndCollect")}</Button>
        <Field label={t("lit.doiField")}>
          <Input value={collectDoi} onChange={(event) => setCollectDoi(event.target.value)} placeholder="10.xxxx/yyyy" />
        </Field>
        <Button onClick={() => void collectByDoi()}>{t("lit.collectByDoi")}</Button>
        <label className="rf-upload-label">
          {t("lit.uploadDoc")}
          <input
            type="file"
            accept=".pdf,.docx"
            className="rf-upload-input"
            disabled={uploadBusy}
            onChange={(event) => void onUpload(event.target.files)}
          />
        </label>
      </div>

      {works.loading ? (
        <LoadingState label={t("lit.readingWorks")} />
      ) : works.error ? (
        <ErrorState message={works.error} onRetry={works.reload} />
      ) : filtered.length === 0 ? (
        <EmptyState icon="book" title={t("lit.emptyTitle")} message={t("lit.emptyMessage")} />
      ) : (
        <ul className="rf-literature-list">
          {filtered.map((work) => (
            <li key={work.itemId}>
              <button className={`rf-literature-row ${selected?.itemId === work.itemId ? "is-selected" : ""}`} onClick={() => { setSelected(work); setReading(null); }}>
                <span className="rf-literature-title">{work.title || t("lit.noTitle")}</span>
                <span className="rf-literature-meta">
                  {work.doi && <span className="rf-mono">{work.doi}</span>}
                  {work.year && <span>{work.year}</span>}
                  <span>{t("lit.citations", { count: work.citationCount })}</span>
                  <StatusBadge tone={TRUST_TONE[work.sourceTrust] ?? "mute"} label={work.sourceTrust} dot />
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {(works.data?.length ?? 0) > 0 && (
        <>
          <div className="rf-spacer-md" />
          <h4 className="rf-section-title">{t("lit.citationNet")}</h4>
          <div className="rf-card">
            <header className="rf-card-head">
              <div className="rf-card-title">
                <div>
                  <h3>{t("lit.citationNet")}</h3>
                  <p>{t("lit.citationNetSub")}</p>
                </div>
              </div>
            </header>
            <div className="rf-card-body">
              <CitationNetwork nodes={citationNodes} edges={citationEdgeList} />
              <p className="rf-hint">{t("lit.citationNetHint")}</p>
            </div>
          </div>
        </>
      )}

      {selected && (
        <div className="rf-literature-detail">
          <h5 className="rf-detail-title">{selected.title}</h5>
          <p className="rf-meta">{t("lit.authors")}{selected.authors.join("、") || t("lit.authorsUnknown")} · {t("lit.venue")}{selected.venue || t("lit.authorsUnknown")} · {t("lit.trust")}{selected.sourceTrust}</p>
          {selected.abstract && <p className="rf-abstract">{selected.abstract}</p>}
          <div className="rf-literature-actions">
            <Button onClick={() => void runReading()} loading={readingBusy}>{t("lit.readExtract")}</Button>
          </div>

          {reading && (
            <div className="rf-reading-result">
              <h6 className="rf-reading-title">{t("lit.readingResultTitle", { source: reading.source, length: reading.sourceTextLength })}</h6>
              <ul className="rf-reading-fields">
                {reading.fields.map((field) => (
                  <li key={field.field}>
                    <span className="rf-reading-field-name">{field.field}</span>
                    <span className="rf-reading-value">{field.value || t("lit.noSupport")}</span>
                    <span className="rf-reading-confidence">{t("lit.confidence")}{field.confidence.toFixed(2)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="rf-literature-notes">
            <h5 className="rf-detail-title">{t("lit.notesTitle", { count: notes.data?.length ?? 0 })}</h5>
            <Field label={t("lit.newNote")}>
              <Input value={noteBody} onChange={(event) => setNoteBody(event.target.value)} placeholder={t("lit.notePlaceholder")} />
            </Field>
            <Button onClick={() => void addNote()} disabled={!noteBody.trim()}>{t("lit.saveNote")}</Button>
            {notes.loading ? (
              <LoadingState label={t("lit.readingNotes")} />
            ) : (notes.data?.length ?? 0) === 0 ? (
              <p className="rf-meta">{t("lit.noNotes")}</p>
            ) : (
              <ul className="rf-note-list">
                {notes.data?.map((note) => (
                  <li key={note.noteId}>{note.body}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}

      {docPreview && (
        <div className="rf-document-result">
          <h5 className="rf-detail-title">{t("lit.importedDoc", { title: docPreview.title || docPreview.relPath })}</h5>
          <p className="rf-meta">
            {t("lit.docKind", { kind: docPreview.kind, pages: docPreview.pageCount, sections: docPreview.sectionCount })}
            {docPreview.textAvailable ? t("lit.nativeText") : t("lit.noNativeText")} · SHA {(docPreview.sha256 ?? "").slice(0, 12)}
          </p>
        </div>
      )}
    </section>
  );
}

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = reader.result as string;
      resolve(result.split(",")[1] ?? "");
    };
    reader.onerror = () => reject(new Error(tStatic("lit.readFileFailed")));
    reader.readAsDataURL(file);
  });
}
