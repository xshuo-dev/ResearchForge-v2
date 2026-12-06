// Local gateway for the ResearchForge web bundle + live sidecar.
//
// The sidecar is a loopback-only process that rejects browser origins
// (`Origin` / `Sec-Fetch-Site`) and requires an `X-RF-Token` header. A browser
// page therefore cannot talk to it directly. This gateway is the only thing that
// should sit between the browser and the sidecar:
//
//   1. it serves the built `apps/web/dist/` bundle (SPA fallback to index.html),
//   2. it proxies `/v1/*` to the sidecar, stripping browser origin headers,
//   3. it injects the launch token and adds permissive CORS for the local test,
//   4. it passes `/v1/stream` SSE through unbuffered.
//
// It never weakens the sidecar: the sidecar still enforces its own token and
// origin guard; the gateway only removes the headers a browser is forced to send.
//
// Usage:
//   node tools/live-gateway.mjs --port 4173
// Env:
//   RF_SIDECAR_URL   e.g. http://127.0.0.1:51234  (required)
//   RF_SIDECAR_TOKEN >= 32 char launch token        (required)
//   RF_WEB_DIST      bundle dir, default apps/web/dist

import { createServer, request as httpRequest } from "node:http";
import { createReadStream, existsSync, statSync } from "node:fs";
import { normalize, resolve, join, extname } from "node:path";
import { fileURLToPath } from "node:url";

const here = resolve(fileURLToPath(import.meta.url));
const repo = resolve(here, "..", "..");

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
}

const PORT = Number(arg("port", process.env.RF_GATEWAY_PORT || "4173"));
const SIDECAR = (process.env.RF_SIDECAR_URL || "").replace(/\/+$/, "");
const TOKEN = process.env.RF_SIDECAR_TOKEN || "";
const DIST = normalize(arg("dist", process.env.RF_WEB_DIST || `${repo}/apps/web/dist`));

if (!SIDECAR || !TOKEN) {
  console.error("RF_SIDECAR_URL and RF_SIDECAR_TOKEN must both be set");
  process.exit(2);
}
if (TOKEN.length < 32) {
  console.error("RF_SIDECAR_TOKEN must be at least 32 characters");
  process.exit(2);
}

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".map": "application/json; charset=utf-8",
};

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
  "Access-Control-Allow-Headers": "content-type, x-rf-token, x-rf-csrf, accept",
  "Access-Control-Expose-Headers": "*",
};

function safeJoin(base, rel) {
  const target = join(base, rel.replace(/^\/+/, ""));
  if (!target.startsWith(base)) return null;
  return target;
}

function serveStatic(req, res) {
  const rel = decodeURIComponent((req.url || "/").split("?")[0]);
  let target = safeJoin(DIST, rel);
  if (!target) {
    res.writeHead(400).end("bad path");
    return;
  }
  if (existsSync(target) && statSync(target).isDirectory()) {
    target = join(target, "index.html");
  }
  // SPA fallback: any non-asset path that has no file on disk serves index.html,
  // so client-side routes such as /live work on a hard refresh.
  if (!existsSync(target) && !extname(target)) {
    target = join(DIST, "index.html");
  }
  if (!existsSync(target)) {
    res.writeHead(404, { "Content-Type": "text/plain" }).end("not found");
    return;
  }
  const ext = extname(target).toLowerCase();
  res.writeHead(200, {
    "Content-Type": MIME[ext] || "application/octet-stream",
    "Cache-Control": ext === ".html" || ext === ".js" || ext === ".mjs" ? "no-cache" : "public, max-age=3600",
  });
  createReadStream(target).pipe(res);
}

function proxy(req, res) {
  const target = new URL(SIDECAR + (req.url || "/"));
  const headers = {};
  for (const [key, value] of Object.entries(req.headers)) {
    const lower = key.toLowerCase();
    // Remove browser-origin signals the sidecar rejects, and hop-by-hop headers.
    if (lower === "origin" || lower === "sec-fetch-site" || lower === "sec-fetch-mode") continue;
    if (["host", "connection", "content-length", "transfer-encoding"].includes(lower)) continue;
    headers[key] = value;
  }
  headers["X-RF-Token"] = TOKEN;
  headers["Host"] = target.host;

  // Buffer the request body and set Content-Length explicitly. Node would
  // otherwise fall back to chunked transfer encoding, which the sidecar's
  // BaseHTTPRequestHandler does not read (it only honors Content-Length),
  // causing every POST to arrive with an empty body.
  const chunks = [];
  let done = false;
  const finish = (err) => {
    if (done) return;
    done = true;
    if (err) {
      if (!res.headersSent) res.writeHead(502, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ error: `request failed: ${err.message}` }));
      return;
    }
    const body = Buffer.concat(chunks);
    if (body.length) headers["Content-Length"] = String(body.length);
    const options = {
      protocol: target.protocol,
      hostname: target.hostname,
      port: target.port,
      method: req.method,
      path: target.pathname + target.search,
      headers,
    };
    const client = httpRequest(options, (upRes) => {
      const outHeaders = { ...CORS, ...upRes.headers };
      res.writeHead(upRes.statusCode || 502, outHeaders);
      upRes.pipe(res);
    });
    client.on("error", (err) => {
      if (!res.headersSent) res.writeHead(502, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ error: `sidecar unreachable: ${err.message}` }));
    });
    client.end(body);
  };
  req.on("data", (chunk) => chunks.push(chunk));
  req.on("end", () => finish(null));
  req.on("error", (err) => finish(err));
}

const server = createServer((req, res) => {
  if (req.method === "OPTIONS") {
    res.writeHead(204, CORS).end();
    return;
  }
  if ((req.url || "").startsWith("/v1/")) {
    proxy(req, res);
    return;
  }
  serveStatic(req, res);
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(
    JSON.stringify({
      ready: true,
      port: PORT,
      sidecar: SIDECAR,
      web: DIST,
      url: `http://127.0.0.1:${PORT}/live`,
    }),
  );
});
