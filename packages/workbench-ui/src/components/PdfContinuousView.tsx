import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";

import { openPdf } from "../lib/pdfjs";
import { useT } from "../lib/i18n";

const PAGE_GAP = 14;
const PAD = 14;
/** One screen of overscan on each side: scrolling never shows an empty page. */
const OVERSCAN_SCREENS = 1;
/** Where inside the visible band a page counts as "the one being read". */
const ANCHOR_RATIO = 0.35;

type Size = { width: number; height: number };
type Box = { index: number; width: number; height: number; top: number };

type RenderEntry = { task?: { cancel?: () => void } };

/**
 * The whole document, scrolled continuously.
 *
 * Only pages near the visible band hold a canvas: each one is a full-page bitmap at
 * 1鈥?脳 device pixel ratio, so keeping a 200-page paper rasterised would exhaust the
 * webview. Slots keep their exact height instead, which keeps the scrollbar honest
 * while pages are added and dropped.
 *
 * All positions are worked out from geometry (`getBoundingClientRect`), never from
 * `scrollTop`, so the reader behaves the same whether this container scrolls itself
 * or an ancestor scrolls around it.
 */
export function PdfContinuousView({
  dataBase64,
  page,
  zoom,
  onPages,
  onPageChange,
}: {
  dataBase64: string;
  /** The page to scroll to when it changes from outside (left nav, prev/next). */
  page: number;
  zoom: number;
  onPages?: (pages: number) => void;
  onPageChange?: (page: number) => void;
}) {
  const host = useRef<HTMLDivElement | null>(null);
  const inner = useRef<HTMLDivElement | null>(null);
  const doc = useRef<PDFDocumentProxy | null>(null);
  const frames = useRef<Map<number, HTMLDivElement>>(new Map());
  const rendered = useRef<Map<number, RenderEntry>>(new Map());
  const generation = useRef(0);
  /** The page this view last asked for; distinguishes outside requests from its own echoes. */
  const lastReported = useRef(1);
  /** True while the zoom is being applied, so the repaint does not report the stale page. */
  const reanchoring = useRef(false);
  const [sizes, setSizes] = useState<Size[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const t = useT();

  // `onPageChange` is read through a ref. Holding it in a `useCallback` dependency made
  // `paint` change on every parent render (the parent passes an inline setter), which
  // re-ran the scroll effect, which called `paint`, which set parent state during an
  // effect 鈥?React reports that as "render phase update" (#321) and remounts the page.
  const onPageChangeRef = useRef(onPageChange);
  useEffect(() => {
    onPageChangeRef.current = onPageChange;
  }, [onPageChange]);

  // -- layout ---------------------------------------------------------------
  const boxes = useMemo<Box[]>(() => pageHeights(sizes, zoom), [sizes, zoom]);

  const totalHeight = boxes.length ? boxes[boxes.length - 1].top + boxes[boxes.length - 1].height + PAD : 0;
  const totalWidth = boxes.reduce((widest, box) => Math.max(widest, box.width), 0);

  // -- document -------------------------------------------------------------
  useEffect(() => {
    let cancelled = false;
    setState("loading");
    setError("");
    setSizes([]);
    lastReported.current = page || 1;
    (async () => {
      try {
        const loaded = await openPdf(dataBase64);
        if (cancelled) {
          void loaded.destroy();
          return;
        }
        const measured: Size[] = [];
        for (let number = 1; number <= loaded.numPages; number += 1) {
          const viewport = (await loaded.getPage(number)).getViewport({ scale: 1 });
          if (cancelled) {
            void loaded.destroy();
            return;
          }
          measured.push({ width: viewport.width, height: viewport.height });
        }
        doc.current = loaded;
        onPages?.(loaded.numPages);
        setSizes(measured);
        setState("ready");
      } catch (cause) {
        if (cancelled) return;
        setState("error");
        setError(cause instanceof Error ? cause.message : String(cause));
      }
    })();
    return () => {
      cancelled = true;
      const held = doc.current;
      doc.current = null;
      if (held) void held.destroy();
    };
    // `page` is the initial position only; `onPages` is a stable setter from the reader.
    // Re-parsing on either identity would reload the whole file on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dataBase64]);

  const release = useCallback((index: number) => {
    const entry = rendered.current.get(index);
    if (!entry) return;
    try {
      entry.task?.cancel?.();
    } catch {
      /* an already-finished render task refuses to cancel; nothing to do */
    }
    rendered.current.delete(index);
    frames.current.get(index)?.replaceChildren();
  }, []);

  const ensure = useCallback(
    async (index: number) => {
      const frame = frames.current.get(index);
      const box = boxes[index - 1];
      const holder = doc.current;
      if (!frame || !box || !holder || rendered.current.has(index)) return;
      const stamp = generation.current;
      rendered.current.set(index, {});
      try {
        const target = await holder.getPage(index);
        if (stamp !== generation.current) return;
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        const viewport = target.getViewport({ scale: zoom * ratio });
        const canvas = document.createElement("canvas");
        canvas.className = "rf-pdf-canvas";
        canvas.width = Math.max(1, Math.floor(viewport.width));
        canvas.height = Math.max(1, Math.floor(viewport.height));
        canvas.style.width = `${Math.floor(box.width)}px`;
        canvas.style.height = `${Math.floor(box.height)}px`;
        frame.replaceChildren(canvas);
        const context = canvas.getContext("2d");
        if (!context) throw new Error("canvas 2d context is unavailable");
        const task = target.render({ canvasContext: context, viewport });
        rendered.current.set(index, { task });
        await task.promise;
      } catch (cause) {
        // A page that will not rasterise must not break scrolling for the rest.
        if (stamp === generation.current) rendered.current.delete(index);
        console.warn("pdf page failed to render", index, cause);
      }
    },
    [boxes, zoom],
  );

  /** Which page is being read at the current scroll position (pure, for tests). */
  const pageAt = useCallback(
    (bandTop: number, bandHeight: number): number => {
      return pageCovering(boxes, bandTop + Math.max(160, bandHeight) * ANCHOR_RATIO);
    },
    [boxes],
  );

  const paint = useCallback(
    (report = true) => {
      const viewport = host.current;
      const track = inner.current;
      if (!viewport || !track || !boxes.length) return;

      const innerRect = track.getBoundingClientRect();
      const hostRect = viewport.getBoundingClientRect();
      const bandTop = Math.max(hostRect.top, 0) - innerRect.top;
      const bandBottom =
        Math.min(hostRect.bottom, window.innerHeight || hostRect.bottom) - innerRect.top;
      const bandHeight = Math.max(160, bandBottom - bandTop);
      const from = bandTop - bandHeight * OVERSCAN_SCREENS;
      const to = bandBottom + bandHeight * OVERSCAN_SCREENS;

      const near = new Set<number>();
      boxes.forEach((box) => {
        if (box.top + box.height >= from && box.top <= to) near.add(box.index);
      });
      near.forEach((index) => void ensure(index));
      [...rendered.current.keys()].forEach((index) => {
        if (!near.has(index)) release(index);
      });

      if (!report || reanchoring.current) return;
      const current = pageAt(bandTop, bandHeight);
      if (current !== lastReported.current) {
        lastReported.current = current;
        onPageChangeRef.current?.(current);
      }
    },
    [boxes, ensure, release, pageAt],
  );

  // Zoom or a new document invalidates every canvas: cancel, drop, repaint.
  useEffect(() => {
    generation.current += 1;
    [...rendered.current.keys()].forEach((index) => release(index));
    rendered.current.clear();
    if (!boxes.length) return;

    // Page heights change with the zoom, so the page being read would slide. Scroll it
    // back to the top of the band first, and only then report the position.
    const keep = lastReported.current;
    const frame = frames.current.get(keep);
    reanchoring.current = true;
    paint(false);
    if (frame && keep > 1) {
      frame.scrollIntoView({ block: "start", inline: "nearest", behavior: "auto" });
    }
    // Layout is settled by the next frame; report from there, never from inside effects.
    const handle = window.requestAnimationFrame(() => {
      reanchoring.current = false;
      paint();
    });
    return () => window.cancelAnimationFrame(handle);
  }, [boxes, release, paint]);

  // Scroll (anywhere) + resize drive which pages are alive. Listening in the capture
  // phase catches a scrolling page as well as this container, so page tracking never
  // depends on which element ended up scrollable.
  useEffect(() => {
    const viewport = host.current;
    if (!viewport) return;
    let frame = 0;
    const onScroll = () => {
      if (frame) return;
      frame = window.requestAnimationFrame(() => {
        frame = 0;
        paint();
      });
    };
    viewport.addEventListener("scroll", onScroll, { passive: true });
    document.addEventListener("scroll", onScroll, { capture: true, passive: true });
    window.addEventListener("resize", onScroll);
    // Older webviews may lack ResizeObserver; scrolling still works without it.
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(onScroll);
    observer?.observe(viewport);
    paint();
    return () => {
      viewport.removeEventListener("scroll", onScroll);
      document.removeEventListener("scroll", onScroll, { capture: true });
      window.removeEventListener("resize", onScroll);
      observer?.disconnect();
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [paint]);

  // An outside request (left nav, prev/next) scrolls to that page; the reader's own
  // echo does not. `scrollIntoView` picks whichever ancestor actually scrolls.
  useEffect(() => {
    if (page === lastReported.current) return;
    const box = boxes[page - 1];
    const frame = frames.current.get(page);
    if (!box || !frame) return;
    lastReported.current = page;
    frame.scrollIntoView({ block: "start", inline: "nearest", behavior: "auto" });
  }, [page, boxes]);

  return (
    <div className="rf-pdf-flow" ref={host} aria-busy={state === "loading"} data-testid="pdf-flow">
      {state === "loading" ? <p className="rf-read-note">{t("pdf.rendering")}</p> : null}
      {state === "error" ? <p className="rf-read-note rf-read-error">{t("pdf.renderFailed", { error })}</p> : null}
      {state === "ready" ? (
        <div className="rf-pdf-flow-inner" ref={inner} style={{ height: totalHeight, width: totalWidth }}>
          {boxes.map((box) => (
            <div
              key={box.index}
              ref={(node) => {
                if (node) frames.current.set(box.index, node);
                else frames.current.delete(box.index);
              }}
              className="rf-pdf-slot"
              style={{ top: box.top, width: box.width, height: box.height }}
              data-page={box.index}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** Layout maths for the continuous reader, kept pure so it can be unit-tested. */
export function pageHeights(sizes: Size[], zoom: number): Box[] {
  let top = PAD;
  return sizes.map((size, offset) => {
    const box = { index: offset + 1, width: size.width * zoom, height: size.height * zoom, top };
    top += box.height + PAGE_GAP;
    return box;
  });
}

/** The page whose box covers `anchor` in inner-document coordinates. */
export function pageCovering(layout: Box[], anchor: number): number {
  const current = layout.find((box) => box.top <= anchor && box.top + box.height >= anchor);
  return current ? current.index : 1;
}
