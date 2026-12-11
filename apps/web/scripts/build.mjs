// Frontend build for ResearchForge Web (static replay build).
//
// Why not Vite: this build sandbox refuses to let Node create child processes
// (`spawn EPERM`), and Vite's esbuild service is a child process. Rollup runs
// entirely inside this process (its native binding is a `.node` addon, not a
// subprocess), so it produces the bundle without spawning anything.
//
// The app is a workspace: `apps/desktop` owns the Tauri shell and the IPC client,
// `packages/workbench-ui` owns every pixel, `packages/contracts` owns the wire types.
// The alias plugin below is what lets all three live in one bundle without publishing.
//
// Usage:  node scripts/build.mjs

import { copyFile, mkdir, readFile, rm, stat, writeFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";

import commonjs from "@rollup/plugin-commonjs";
import json from "@rollup/plugin-json";
import { nodeResolve } from "@rollup/plugin-node-resolve";
import replace from "@rollup/plugin-replace";
import typescript from "@rollup/plugin-typescript";
import { rollup } from "rollup";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const repo = path.resolve(root, "..", "..");
const dist = path.join(root, "dist");
const ui = path.join(repo, "packages", "workbench-ui", "src");
const brand = path.join(ui, "assets", "brand");

/** Workspace package aliases -> source entry files. */
const ALIASES = {
  "@rf/contracts": path.join(repo, "packages", "contracts", "ts", "index.ts"),
  "@rf/workbench-ui": path.join(ui, "index.ts"),
};

function workspaceAlias() {
  return {
    name: "rf-workspace-alias",
    resolveId(source) {
      if (Object.hasOwn(ALIASES, source)) return ALIASES[source];
      if (source.startsWith("@rf/contracts/")) {
        return path.join(
          repo,
          "packages",
          "contracts",
          "ts",
          `${source.slice("@rf/contracts/".length)}.ts`,
        );
      }
      if (source.startsWith("@rf/workbench-ui/")) {
        return path.join(ui, `${source.slice("@rf/workbench-ui/".length)}.ts`);
      }
      return null;
    },
  };
}

function html(scriptName, styleName, title) {
  return `<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>${title}</title>
    <link rel="icon" href="./favicon.ico" />
    <link rel="icon" type="image/svg+xml" href="./favicon.svg" />
    <link rel="icon" type="image/png" sizes="32x32" href="./favicon-32.png" />
    <link rel="icon" type="image/png" sizes="16x16" href="./favicon-16.png" />
    <link rel="stylesheet" href="./${styleName}" />
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="./${scriptName}"></script>
  </body>
</html>
`;
}

function minifyCss(css) {
  return css
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\s*([{}:;,>])\s*/g, "$1")
    .replace(/;}/g, "}")
    .replace(/\s+/g, " ")
    .trim();
}


/** Monaco's ES modules import `.css`. Collect those files instead of parsing them. */
function collectCss(bucket) {
  return {
    name: "collect-css",
    async load(id) {
      if (!id.endsWith(".css")) return null;
      // Rollup loads modules concurrently, so the arrival order is not stable. Key the
      // stylesheet by module id and sort when joining: without this the vendor CSS block
      // changes between two builds of identical sources and the bundle is not auditable.
      bucket.push([id, await readFile(id, "utf8")]);
      return "export default {};";
    },
  };
}

async function build() {
  await rm(dist, { recursive: true, force: true });
  await mkdir(dist, { recursive: true });

  const vendorCss = [];
  const bundle = await rollup({
    input: path.join(root, "src", "main.tsx"),
    plugins: [
      collectCss(vendorCss),
      workspaceAlias(),
      replace({
        preventAssignment: true,
        values: { "process.env.NODE_ENV": JSON.stringify("production") },
      }),
      nodeResolve({
        browser: true,
        extensions: [".tsx", ".ts", ".jsx", ".js", ".json"],
        modulePaths: [path.join(root, "node_modules"), path.join(repo, "node_modules")],
      }),
      commonjs({ transformMixedEsModules: true }),
      json({ preferConst: true }),
      typescript({
        tsconfig: path.join(root, "tsconfig.json"),
        // Rollup only transforms files matched by the plugin filter. The workspace
        // sources live outside apps/web, so they must be listed explicitly or they
        // reach Rollup untransformed and fail to parse as JavaScript.
        include: [
          path.join(root, "src", "**", "*.ts"),
          path.join(root, "src", "**", "*.tsx"),
          path.join(ui, "**", "*.ts"),
          path.join(ui, "**", "*.tsx"),
          path.join(repo, "packages", "contracts", "ts", "**", "*.ts"),
        ],
        compilerOptions: {
          outDir: undefined,
          declaration: false,
          declarationMap: false,
          sourceMap: false,
          noEmit: false,
          noUnusedLocals: false,
          noUnusedParameters: false,
        },
        exclude: ["node_modules/**"],
      }),
    ],
    onwarn(warning, warn) {
      if (warning.code === "CIRCULAR_DEPENDENCY") return;
      warn(warning);
    },
  });

  await bundle.write({
    dir: dist,
    format: "esm",
    sourcemap: false,
    entryFileNames: "app.js",
    chunkFileNames: "chunks/[name]-[hash].js",
    assetFileNames: "assets/[name]-[hash][extname]",
  });
  await bundle.close();

  const tokens = await readFile(path.join(ui, "tokens.css"), "utf8");
  const vendor = vendorCss
    .slice()
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
    .map((entry) => entry[1])
    .join("\n");
  const styles = await readFile(path.join(ui, "styles.css"), "utf8");
  await writeFile(path.join(dist, "app.css"), minifyCss(`${tokens}\n${vendor}\n${styles}`), "utf8");

  // Content-hashed asset URLs. A host that caches CSS for an hour would otherwise keep
  // serving the previous stylesheet after a rebuild - which is exactly how a layout
  // change can look "broken" on a machine that loaded the site an hour ago.
  const stamp = (buffer) => createHash("sha256").update(buffer).digest("hex").slice(0, 10);
  const jsBody = await readFile(path.join(dist, "app.js"));
  const cssBody = await readFile(path.join(dist, "app.css"));
  await writeFile(
    path.join(dist, "index.html"),
    html(
      `app.js?v=${stamp(jsBody)}`,
      `app.css?v=${stamp(cssBody)}`,
      "ResearchForge · 科研工作台（Web 静态回放）",
    ),
    "utf8",
  );

  const notice = path.join(root, "THIRD_PARTY_NOTICES.md");
  if (await stat(notice).then(() => true, () => false)) {
    await copyFile(notice, path.join(dist, "THIRD_PARTY_NOTICES.md"));
  }

  // Brand favicons (Scheme D) - copied next to index.html so the
  // <link rel="icon"> tags resolve in the built app.
  for (const asset of ["favicon.ico", "favicon.svg", "favicon-32.png", "favicon-16.png"]) {
    await copyFile(path.join(brand, asset), path.join(dist, asset));
  }

  // pdf.js parses off the UI thread only when its worker module is a real URL. A
  // single-file bundle cannot point `workerSrc` at something that does not exist on
  // disk, so ship it next to app.js (the reader resolves it against import.meta.url).
  await copyFile(
    path.join(repo, "node_modules", "pdfjs-dist", "build", "pdf.worker.min.mjs"),
    path.join(dist, "pdf.worker.mjs"),
  );

  // Monaco asks for a language-service worker even though every language used here
  // tokenises on the main thread. A same-origin no-op script satisfies it without a
  // `blob:` URL, which the desktop content security policy refuses.
  await writeFile(path.join(dist, "monaco.worker.js"), "self.onmessage = function () {};\n", "utf8");

  const js = await stat(path.join(dist, "app.js"));
  const css = await stat(path.join(dist, "app.css"));
  console.log(`build ok: dist/app.js ${js.size} bytes, dist/app.css ${css.size} bytes`);
}

await build();
