declare module "pdfjs-dist/build/pdf.worker.min.mjs" {
  /** Only the entry point pdf.js looks up on `globalThis.pdfjsWorker`. */
  export const WorkerMessageHandler: unknown;
}
