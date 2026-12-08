/**
 * pdf.js loader for the reading workspace.
 *
 * Why this exists: the desktop and web bundles are single-file ESM builds, so there is
 * no separate `pdf.worker.mjs` asset on disk for `GlobalWorkerOptions.workerSrc` to
 * point at. pdf.js has an official in-process path for exactly that case: when
 * `globalThis.pdfjsWorker` is set, it skips worker creation and runs the parser on the
 * current thread (see `PDFWorker._setupFakeWorkerGlobal`). Setting it explicitly avoids
 * a failing `new Worker("./pdf.worker.mjs")` fetch plus the console noise it produces.
 *
 * Trade-off, stated plainly: parsing happens on the UI thread. The reader renders one
 * page at a time, which keeps that cost bounded; a whole-document scroll view would need
 * a real worker asset.
 */
type PdfjsModule = typeof import("pdfjs-dist");

let loading: Promise<PdfjsModule> | null = null;

export function loadPdfjs(): Promise<PdfjsModule> {
  if (!loading) {
    loading = (async () => {
      const [pdfjs, worker] = await Promise.all([
        import("pdfjs-dist"),
        import("pdfjs-dist/build/pdf.worker.min.mjs"),
      ]);
      (globalThis as unknown as { pdfjsWorker?: unknown }).pdfjsWorker = worker;
      return pdfjs;
    })().catch((cause) => {
      loading = null;
      throw cause;
    });
  }
  return loading;
}

/** Decode the base64 payload the sidecar returns into the bytes pdf.js expects. */
export function base64ToBytes(base64: string): Uint8Array {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return bytes;
}
