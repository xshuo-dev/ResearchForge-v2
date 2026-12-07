import { useState } from "react";

import type {
  LiteratureDocument,
  LiteratureNote,
  LiteratureReading,
  LiteratureWork,
} from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input, SearchBar } from "../ui/Form";

const TRUST_TONE: Record<string, "ok" | "warn" | "bad" | "info" | "mute" | "accent"> = {
  peer_reviewed: "ok",
  repository: "info",
  preprint: "warn",
  unknown: "mute",
};

export default function LiteratureLibrary({
  projectId,
  onMutated,
}: {
  projectId: string;
  onMutated: () => void;
}) {
  const { live, notify } = useWorkbench();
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
      notify({ tone: "ok", title: "检索完成", message: `命中 ${hits.length} 条，已去重收藏` });
      works.reload();
    } catch (cause) {
      notify({ tone: "bad", title: "检索失败", message: live.errorMessage(cause) });
    }
  };

  const collectByDoi = async () => {
    if (!live || !collectDoi.trim()) return;
    try {
      const result = await live.fetchLiteratureByDoi(projectId, { doi: collectDoi.trim(), collect: true });
      const hits = (result.fetch as { works?: LiteratureWork[] }).works ?? [];
      notify({ tone: "ok", title: "DOI 获取完成", message: `命中 ${hits.length} 条` });
      works.reload();
    } catch (cause) {
      notify({ tone: "bad", title: "DOI 获取失败", message: live.errorMessage(cause) });
    }
  };

  const addNote = async () => {
    if (!live || !selected || !noteBody.trim()) return;
    try {
      await live.addLiteratureNote(projectId, selected.itemId, { body: noteBody.trim(), kind: "note" });
      setNoteBody("");
      notes.reload();
    } catch (cause) {
      notify({ tone: "bad", title: "笔记保存失败", message: live.errorMessage(cause) });
    }
  };

  const runReading = async () => {
    if (!live || !selected) return;
    setReadingBusy(true);
    try {
      const result = await live.readLiterature(projectId, selected.itemId, { text: "" });
      setReading(result);
      notify({ tone: "ok", title: "文献阅读完成", message: `提取 ${result.fields.length} 个字段（${result.source}）` });
    } catch (cause) {
      notify({ tone: "bad", title: "阅读失败", message: live.errorMessage(cause) });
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
      notify({ tone: "ok", title: "文档已导入", message: "已解析并纳入文献库" });
    } catch (cause) {
      notify({ tone: "bad", title: "导入失败", message: live.errorMessage(cause) });
    } finally {
      setUploadBusy(false);
      onMutated();
    }
  };

  const filtered = works.data?.filter((work) => (query ? work.title.toLowerCase().includes(query.toLowerCase()) : true)) ?? [];

  return (
    <section className="rf-section">
      <h4 className="rf-section-title">文献库（{works.data?.length ?? 0}）</h4>

      <div className="rf-literature-toolbar">
        <SearchBar value={query} onChange={setQuery} onSearch={() => void runSearch()} placeholder="关键词检索文献…" />
        <Button variant="primary" icon="search" onClick={() => void runSearch()}>检索并收藏</Button>
        <Field label="DOI 获取">
          <Input value={collectDoi} onChange={(event) => setCollectDoi(event.target.value)} placeholder="10.xxxx/yyyy" />
        </Field>
        <Button onClick={() => void collectByDoi()}>按 DOI 收藏</Button>
        <label className="rf-upload-label">
          上传文档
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
        <LoadingState label="读取文献…" />
      ) : works.error ? (
        <ErrorState message={works.error} onRetry={works.reload} />
      ) : filtered.length === 0 ? (
        <EmptyState icon="book" title="暂无文献" message="通过检索、DOI 获取或上传文档向文献库添加文献。" />
      ) : (
        <ul className="rf-literature-list">
          {filtered.map((work) => (
            <li key={work.itemId}>
              <button className={`rf-literature-row ${selected?.itemId === work.itemId ? "is-selected" : ""}`} onClick={() => { setSelected(work); setReading(null); }}>
                <span className="rf-literature-title">{work.title || "(无标题)"}</span>
                <span className="rf-literature-meta">
                  {work.doi && <span className="rf-mono">{work.doi}</span>}
                  {work.year && <span>{work.year}</span>}
                  <span>引用 {work.citationCount}</span>
                  <StatusBadge tone={TRUST_TONE[work.sourceTrust] ?? "mute"} label={work.sourceTrust} dot />
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {selected && (
        <div className="rf-literature-detail">
          <h5 className="rf-detail-title">{selected.title}</h5>
          <p className="rf-meta">作者：{selected.authors.join("、") || "未知"} · 期刊：{selected.venue || "未知"} · 来源可信度：{selected.sourceTrust}</p>
          {selected.abstract && <p className="rf-abstract">{selected.abstract}</p>}
          <div className="rf-literature-actions">
            <Button onClick={() => void runReading()} loading={readingBusy}>阅读提取</Button>
          </div>

          {reading && (
            <div className="rf-reading-result">
              <h6 className="rf-reading-title">结构化阅读（来源：{reading.source}，文本长度 {reading.sourceTextLength}）</h6>
              <ul className="rf-reading-fields">
                {reading.fields.map((field) => (
                  <li key={field.field}>
                    <span className="rf-reading-field-name">{field.field}</span>
                    <span className="rf-reading-value">{field.value || "（原文无支撑）"}</span>
                    <span className="rf-reading-confidence">置信度 {field.confidence.toFixed(2)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="rf-literature-notes">
            <h5 className="rf-detail-title">文献笔记（{notes.data?.length ?? 0}）</h5>
            <Field label="新增笔记">
              <Input value={noteBody} onChange={(event) => setNoteBody(event.target.value)} placeholder="记录对该文献的理解…" />
            </Field>
            <Button onClick={() => void addNote()} disabled={!noteBody.trim()}>保存笔记</Button>
            {notes.loading ? (
              <LoadingState label="读取笔记…" />
            ) : (notes.data?.length ?? 0) === 0 ? (
              <p className="rf-meta">暂无笔记。</p>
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
          <h5 className="rf-detail-title">已导入文档：{docPreview.title || docPreview.relPath}</h5>
          <p className="rf-meta">
            类型 {docPreview.kind} · {docPreview.pageCount} 页 · {docPreview.sectionCount} 节 ·
            {docPreview.textAvailable ? " 含原生文本" : " 无原生文本（可能为扫描件）"} · SHA {(docPreview.sha256 ?? "").slice(0, 12)}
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
    reader.onerror = () => reject(new Error("读取文件失败"));
    reader.readAsDataURL(file);
  });
}
