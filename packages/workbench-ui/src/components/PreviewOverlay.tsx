import { useEffect, useMemo, useRef, useState } from "react";

import type { Preview } from "../lib/types";
import { formatBytes } from "../lib/format";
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

function modeLabel(mode: EditorMode): string {
  if (mode === "edit") return "编辑";
  if (mode === "diff") return "差异";
  return "只读";
}

export default function PreviewOverlay({ preview, path, loading, onClose, onSave, onDelete }: Props) {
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
      setNotice(`保存失败：${String((error as Error)?.message ?? error)}`);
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
      setNotice(`删除失败：${String((error as Error)?.message ?? error)}`);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="overlay" onClick={onClose} role="presentation">
      <div className="preview" ref={panelRef} tabIndex={-1} onClick={(event) => event.stopPropagation()} role="dialog" aria-modal="true" aria-label="文件预览">
        <header className="preview-head">
          <span className="preview-icon">{iconFor(path)}</span>
          <div className="preview-title">
            <strong>{path}</strong>
            <span className="preview-sub">
              {preview ? `${preview.kind} · ${formatBytes(preview.bytes)}` : loading ? "读取中…" : "—"}
              {preview?.kind === "pdf" ? ` · ${preview.pages} 页` : ""}
              {preview?.kind === "code" || preview?.kind === "text" ? ` · ${modeLabel(mode)}` : ""}
            </span>
          </div>
          {(preview?.kind === "code" || preview?.kind === "text") && (
            <div className="editor-actions">
              <Button size="sm" variant={mode === "readonly" ? "primary" : "ghost"} onClick={() => setMode("readonly")}>
                只读
              </Button>
              {editable && (
                <Button size="sm" variant={mode === "edit" ? "primary" : "ghost"} onClick={() => setMode("edit")}>
                  编辑
                </Button>
              )}
              <Button size="sm" variant={mode === "diff" ? "primary" : "ghost"} onClick={() => setMode("diff")}>
                差异
              </Button>
              {mode === "edit" && (
                <Button size="sm" variant="primary" onClick={save} disabled={saving || !dirty}>
                  {saving ? "保存中…" : "保存"}
                </Button>
              )}
              {onDelete && (
                <Button size="sm" variant="danger" onClick={remove} disabled={saving}>
                  删除
                </Button>
              )}
            </div>
          )}
          <button className="close" onClick={onClose} aria-label="关闭预览">
            ✕
          </button>
        </header>
        {notice && <p className="preview-notice">{notice}</p>}
        <div className="preview-body">
          {loading && <p className="empty">正在从工作区读取文件…</p>}
          {!loading && !preview && <p className="empty">无法预览该文件。</p>}
          {preview?.kind === "image" && (
            <div className="preview-image-wrap">
              <img src={preview.dataUrl} alt={path} />
              <p className="preview-note">
                二进制文件经后端读取为 data URL，仅在本机窗口内渲染，不经过任何网络通道。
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
                共 {preview.totalRows} 行，显示前 {preview.shownRows} 行
                {preview.truncated ? "（已截断）" : ""}。
              </p>
            </div>
          )}
          {preview?.kind === "markdown" && <Markdown text={preview.text} />}
          {preview?.kind === "pdf" && (
            <div className="pdf-view">
              <p className="preview-note">
                只读取文本层（{preview.pages} 页），不执行 PDF 内嵌脚本，也不渲染页面位图。
                {preview.note ? ` ${preview.note}` : ""}
              </p>
              <pre className="text-view">{preview.text || "（该 PDF 没有可提取的文本层）"}</pre>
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
