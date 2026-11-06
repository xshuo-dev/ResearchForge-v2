import { useEffect } from "react";

import type { Preview } from "../lib/types";
import { formatBytes } from "../lib/format";
import Markdown, { highlightPython } from "./Markdown";
import { iconFor } from "./Conversation";

interface Props {
  preview: Preview | null;
  path: string;
  loading: boolean;
  onClose: () => void;
}

export default function PreviewOverlay({ preview, path, loading, onClose }: Props) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="overlay" onClick={onClose} role="presentation">
      <div className="preview" onClick={(event) => event.stopPropagation()} role="dialog" aria-label="文件预览">
        <header className="preview-head">
          <span className="preview-icon">{iconFor(path)}</span>
          <div className="preview-title">
            <strong>{path}</strong>
            <span className="preview-sub">
              {preview ? `${preview.kind} · ${formatBytes(preview.bytes)}` : loading ? "读取中…" : "—"}
            </span>
          </div>
          <button className="close" onClick={onClose} aria-label="关闭预览">
            ✕
          </button>
        </header>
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
          {preview?.kind === "code" && (
            <div className="code-view">
              {preview.text.split(/\r?\n/).map((line, index) => (
                <div key={`l-${index}`} className="code-line">
                  <span className="code-lineno">{String(index + 1).padStart(3, " ")}</span>
                  <code className="code-text">{highlightPython(line) as React.ReactNode}</code>
                </div>
              ))}
            </div>
          )}
          {(preview?.kind === "text" || preview?.kind === "json") && (
            <pre className="text-view">{preview.text}</pre>
          )}
        </div>
      </div>
    </div>
  );
}
