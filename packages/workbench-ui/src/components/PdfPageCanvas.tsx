import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";

import { base64ToBytes, loadPdfjs } from "../lib/pdfjs";
import { useT } from "../lib/i18n";

type Props = {
  /** The PDF bytes, base64-encoded, as returned by `projectPdfBytes`. */
  dataBase64: string;
  page: number;
  scale: number;
  onPages?: (pages: number) => void;
};

/**
 * Renders one page of the original PDF into a canvas.
 *
 * The parsed paragraph list tells the reader *what* the paper says; this component
 * shows *how* the page actually looks (two-column layouts, figures, footnotes), which
 * is the part text extraction throws away. The document is parsed once per file and
 * cached, so paging and zooming only re-render.
 */
export function PdfPageCanvas({ dataBase64, page, scale, onPages }: Props) {
  const host = useRef<HTMLDivElement | null>(null);
  const cache = useRef<{ key: string; doc: PDFDocumentProxy } | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [error, setError] = useState("");
  const t = useT();

  useEffect(() => {
    let cancelled = false;

    const render = async () => {
      setState("loading");
      setError("");
      try {
        const pdfjs = await loadPdfjs();
        let doc = cache.current?.key === dataBase64 ? cache.current.doc : null;
        if (!doc) {
          const loaded = await pdfjs.getDocument({
            data: base64ToBytes(dataBase64),
            // Never let an embedded script run: the reader only rasterises pages.
            isEvalSupported: false,
          }).promise;
          if (cancelled) {
            void loaded.destroy();
            return;
          }
          if (cache.current) void cache.current.doc.destroy();
          cache.current = { key: dataBase64, doc: loaded };
          doc = loaded;
        }

        onPages?.(doc.numPages);
        const number = Math.min(Math.max(1, page), doc.numPages);
        const target = await doc.getPage(number);
        if (cancelled) return;

        const viewport = target.getViewport({ scale });
        const node = host.current;
        if (!node) return;
        const canvas = document.createElement("canvas");
        canvas.className = "rf-pdf-canvas";
        canvas.width = Math.max(1, Math.floor(viewport.width));
        canvas.height = Math.max(1, Math.floor(viewport.height));
        node.replaceChildren(canvas);

        const context = canvas.getContext("2d");
        if (!context) throw new Error("canvas 2d context is unavailable");
        await target.render({ canvasContext: context, viewport }).promise;
        if (cancelled) return;
        setState("ready");
      } catch (cause) {
        if (cancelled) return;
        setState("error");
        setError(cause instanceof Error ? cause.message : String(cause));
      }
    };

    void render();
    return () => {
      cancelled = true;
    };
  }, [dataBase64, page, scale]);

  // Drop the parsed document when the reader leaves the file.
  useEffect(
    () => () => {
      const held = cache.current;
      cache.current = null;
      if (held) void held.doc.destroy();
    },
    [],
  );

  return (
    <div className="rf-pdf-page">
      <div className="rf-pdf-stage" ref={host} aria-busy={state === "loading"} />
      {state === "loading" ? <p className="rf-read-note">{t("pdf.rendering")}</p> : null}
      {state === "error" ? <p className="rf-read-note rf-read-error">{t("pdf.renderFailed", { error })}</p> : null}
    </div>
  );
}
