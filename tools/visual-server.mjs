#!/usr/bin/env node
/**
 * Zero-dependency static server for the visual baseline.
 *
 * Serves a prebuilt SPA (default `apps/web/dist`) with history fallback so
 * `/cloud` and `/live` resolve to index.html, and the workbench's hash routes
 * keep working unchanged. It exists so Playwright can render the real UI without
 * launching Tauri or a sidecar.
 *
 * Usage: node tools/visual-server.mjs [--port 4318] [--root apps/web/dist]
 */
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize, resolve } from "node:path";

const args = process.argv.slice(2);
const readFlag = (name, fallback) => {
  const index = args.indexOf(`--${name}`);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
};

const port = Number(readFlag("port", process.env.PORT ?? "4318"));
const root = resolve(readFlag("root", "apps/web/dist"));

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
  ".map": "application/json; charset=utf-8",
};

if (!existsSync(join(root, "index.html"))) {
  console.error(`[visual-server] missing ${join(root, "index.html")} — run the web build first.`);
  process.exit(1);
}

const server = createServer((request, response) => {
  const url = new URL(request.url ?? "/", "http://localhost");
  const requested = normalize(decodeURIComponent(url.pathname)).replace(/^([/\\])+/, "");
  let file = join(root, requested);

  // Directory or unknown route (SPA): fall back to the shell.
  if (!existsSync(file) || statSync(file).isDirectory()) {
    file = join(root, "index.html");
  }
  if (!file.startsWith(root)) {
    response.writeHead(403).end("forbidden");
    return;
  }

  response.writeHead(200, {
    "content-type": MIME[extname(file).toLowerCase()] ?? "application/octet-stream",
    "cache-control": "no-store",
  });
  createReadStream(file).pipe(response);
});

server.listen(port, "127.0.0.1", () => {
  console.log(`[visual-server] http://127.0.0.1:${port} serving ${root}`);
});
