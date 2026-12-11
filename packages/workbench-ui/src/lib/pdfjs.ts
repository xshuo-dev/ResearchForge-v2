/**
 * pdf.js loader for the reading workspace.
 *
 * Two things decide whether continuous scrolling feels smooth:
 *
 * 1. **A real worker thread.** Both build scripts copy `pdf.worker.min.mjs` to
 *    `dist/pdf.worker.mjs`. The URL is resolved against the entry script, not against
 *    `import.meta.url`: this module is bundled into a lazily loaded chunk, where
 *    `import.meta.url` points inside `chunks/` at a file that does not exist there.
 * 2. **A fallback that is decided before parsing.** pdf.js caches its fake-worker
 *    loader in a private static field, so once a worker attempt has failed, switching
 *    to in-process parsing afterwards has no effect. The capability is therefore
 *    probed up front and one path is chosen.
 *
 * The probe does not use a `blob:` worker: the desktop shell's content security policy
 * only allows same-origin workers, and a probe that throws there would wrongly send
 * every desktop user down the in-process path.
 */
type PdfjsModule = typeof import("pdfjs-dist");

let loading: Promise<PdfjsModule> | null = null;

/** The worker sits next to the entry script (dist root), whatever chunk imports this. */
export function workerUrl(): string {
  const entry =
    document.querySelector('script[type="module"][src]')?.getAttribute("src") ?? "./app.js";
  return new URL("pdf.worker.mjs", new URL(entry, document.baseURI)).href;
}

function workerConstructorAvailable(): boolean {
  return typeof Worker !== "undefined";
}

/** Does the shipped worker asset exist? HEAD first, with a ranged GET for servers that
 *  reject HEAD (the static dev servers answer 404 to it). */
async function assetExists(url: string): Promise<boolean> {
  try {
    const head = await fetch(url, { method: "HEAD", cache: "no-store" });
    if (head.ok) return true;
    if (head.status !== 405 && head.status !== 501) return false;
    const ranged = await fetch(url, { headers: { Range: "bytes=0-0" }, cache: "no-store" });
    return ranged.ok || ranged.status === 206;
  } catch {
    return false;
  }
}

async function prepare(pdfjs: PdfjsModule): Promise<PdfjsModule> {
  const url = workerUrl();
  if (workerConstructorAvailable() && (await assetExists(url))) {
    pdfjs.GlobalWorkerOptions.workerSrc = url;
    return pdfjs;
  }
  // No usable worker asset: parse on this thread using the bundled worker module.
  const worker = await import("pdfjs-dist/build/pdf.worker.min.mjs");
  (globalThis as unknown as { pdfjsWorker?: unknown }).pdfjsWorker = worker;
  return pdfjs;
}

export function loadPdfjs(): Promise<PdfjsModule> {
  if (!loading) {
    loading = (async () => prepare(await import("pdfjs-dist")))().catch((cause) => {
      loading = null;
      throw cause;
    });
  }
  return loading;
}

/** Open a base64 PDF. Never executes embedded JavaScript: pages are only rasterised. */
export async function openPdf(dataBase64: string) {
  const pdfjs = await loadPdfjs();
  return await pdfjs.getDocument({ data: base64ToBytes(dataBase64), isEvalSupported: false }).promise;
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
