import { useEffect, useMemo, useRef, useState } from "react";

import type { Preview } from "../lib/types";
import { formatBytes } from "../lib/format";
import { useT } from "../lib/i18n";
import { Button } from "./ui/Button";
import { useModalFocus } from "./ui/Overlay";
import Markdown from "./Markdown";
import { iconFor } from "./Conversation";
import { CodeEditor, type EditorMode } from "./CodeEditor";

interface Props {
  preview: Preview | null;
  path: string;
  loading: boolean;
  onClose: () => void;
  /** Present only when the host can save this file back (live projects). */
  onSave?: (text: string) => Promise<string>;
  onDelete?: () => Promise<string>;
}

function modeLabel(mode: EditorMode, tr: (key: string) => string): string {
  if (mode === "edit") return tr("pv.modeEdit");
  if (mode === "diff") return tr("pv.modeDiff");
  return tr("pv.modeReadonly");
}

export default function PreviewOverlay({ preview, path, loading, onClose, onSave, onDelete }: Props) {
  const t = useT();
  const [mode, setMode] = useState<EditorMode>("readonly");
  const [draft, setDraft] = useState<string>("");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string>("");

  const text = preview && "text" in preview ? preview.text : "";
  const original = useMemo(() => text, [text]);
  const dirty = mode === "edit" && draft !== original;

  useEffect(() => {
    setMode("readonly");
    setDraft(text);
    setNotice("");
  }, [text, path]);

  const editable = Boolean(onSave);
  const panelRef = useRef<HTMLDivElement>(null);
  // Escape, focus trap and scroll lock shared with Dialog.
  useModalFocus(panelRef, onClose);

  async function save() {
    if (!onSave) return;
    setSaving(true);
    try {
      const message = await onSave(draft);
      setNotice(message);
      setMode("readonly");
    } catch (error) {
      setNotice(t("pv.saveFailed", { error: String((error as Error)?.message ?? error) }));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!onDelete) return;
    setSaving(true);
    try {
      setNotice(await onDelete());
    } catch (error) {
      setNotice(t("pv.deleteFailed", { error: String((error as Error)?.message ?? error) }));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="overlay" onClick={onClose} role="presentation">
      <div className="preview" ref={panelRef} tabIndex={-1} onClick={(event) => event.stopPropagation()} role="dialog" aria-modal="true" aria-label={t("pv.overlayAria")}>
        <header className="preview-head">
          <span className="preview-icon">{iconFor(path)}</span>
          <div className="preview-title">
            <strong>{path}</strong>
            <span className="preview-sub">
              {preview ? `${preview.kind} · ${formatBytes(preview.bytes)}` : loading ? t("pv.reading") : "—"}
              {preview?.kind === "pdf" ? t("pv.pageSuffix", { n: preview.pages }) : ""}
              {preview?.kind === "code" || preview?.kind === "text" ? ` · ${modeLabel(mode, t)}` : ""}
            </span>
          </div>
          {(preview?.kind === "code" || preview?.kind === "text") && (
            <div className="editor-actions">
              <Button size="sm" variant={mode === "readonly" ? "primary" : "ghost"} onClick={() => setMode("readonly")}>
                {t("pv.modeReadonly")}
              </Button>
              {editable && (
                <Button size="sm" variant={mode === "edit" ? "primary" : "ghost"} onClick={() => setMode("edit")}>
                  {t("pv.modeEdit")}
                </Button>
              )}
              <Button size="sm" variant={mode === "diff" ? "primary" : "ghost"} onClick={() => setMode("diff")}>
                {t("pv.modeDiff")}
              </Button>
              {mode === "edit" && (
                <Button size="sm" variant="primary" onClick={save} disabled={saving || !dirty}>
                  {saving ? t("pv.saving") : t("pv.save")}
                </Button>
              )}
              {onDelete && (
                <Button size="sm" variant="danger" onClick={remove} disabled={saving}>
                  {t("pv.delete")}
                </Button>
              )}
            </div>
          )}
          <button className="close" onClick={onClose} aria-label={t("pv.closePreview")}>
            ✕
          </button>
        </header>
        {notice && <p className="preview-notice">{notice}</p>}
        <div className="preview-body">
          {loading && <p className="empty">{t("pv.readingFile")}</p>}
          {!loading && !preview && <p className="empty">{t("pv.cannotPreview")}</p>}
          {preview?.kind === "image" && (
            <div className="preview-image-wrap">
              <img src={preview.dataUrl} alt={path} />
              <p className="preview-note">
                {t("pv.imageNote")}
              </p>
            </div>
          )}
          {preview?.kind === "table" && (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    {preview.columns.map((column, i) => (
                      <th key={`${column}-${i}`}>{column}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((row, r) => (
                    <tr key={`r-${r}`}>
                      {row.map((cell, c) => (
                        <td key={`c-${r}-${c}`}>{cell}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="preview-note">
                {t("pv.tableNote", { total: preview.totalRows, shown: preview.shownRows })}
                {preview.truncated ? t("pv.truncated") : ""}
              </p>
            </div>
          )}
          {preview?.kind === "markdown" && <Markdown text={preview.text} />}
          {preview?.kind === "pdf" && (
            <div className="pdf-view">
              <p className="preview-note">
                {t("pv.pdfNote", { n: preview.pages })}
                {preview.note ? ` ${preview.note}` : ""}
              </p>
              <pre className="text-view">{preview.text || t("pv.noTextLayer")}</pre>
            </div>
          )}
          {preview?.kind === "code" && (
            <CodeEditor
              value={mode === "edit" ? draft : preview.text}
              language={preview.language ?? "python"}
              mode={mode}
              original={original}
              onChange={setDraft}
            />
          )}
          {(preview?.kind === "text" || preview?.kind === "json") && (
            <CodeEditor
              value={mode === "edit" ? draft : preview.text}
              language={preview.kind === "json" ? "json" : preview.language ?? "text"}
              mode={mode === "edit" ? "edit" : mode === "diff" ? "diff" : "readonly"}
              original={original}
              onChange={setDraft}
            />
          )}
        </div>
      </div>
    </div>
  );
}
