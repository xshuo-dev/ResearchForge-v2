// Frontend build for ResearchForge Desktop.
//
// Why not Vite: this build sandbox refuses to let Node create child processes
// (`spawn EPERM`), and Vite's esbuild service is a child process. Rollup runs
// entirely inside this process (its native binding is a `.node` addon, not a
// subprocess), so it produces the bundle without spawning anything.
//
// Usage:  node scripts/build.mjs

import { copyFile, mkdir, readFile, rm, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import commonjs from "@rollup/plugin-commonjs";
import { nodeResolve } from "@rollup/plugin-node-resolve";
import replace from "@rollup/plugin-replace";
import typescript from "@rollup/plugin-typescript";
import { rollup } from "rollup";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const dist = path.join(root, "dist");

function html(scriptName, styleName) {
  return `<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>ResearchForge · 科研工作台</title>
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

async function build() {
  await rm(dist, { recursive: true, force: true });
  await mkdir(dist, { recursive: true });

  const bundle = await rollup({
    input: path.join(root, "src", "main.tsx"),
    plugins: [
      replace({
        preventAssignment: true,
        values: { "process.env.NODE_ENV": JSON.stringify("production") },
      }),
      nodeResolve({ browser: true, extensions: [".tsx", ".ts", ".jsx", ".js", ".json"] }),
      commonjs({ transformMixedEsModules: true }),
      typescript({
        tsconfig: path.join(root, "tsconfig.json"),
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
    file: path.join(dist, "app.js"),
    format: "esm",
    sourcemap: false,
    inlineDynamicImports: true,
  });
  await bundle.close();

  const cssRaw = await readFile(path.join(root, "src", "styles.css"), "utf8");
  await writeFile(path.join(dist, "app.css"), minifyCss(cssRaw), "utf8");
  await writeFile(path.join(dist, "index.html"), html("app.js", "app.css"), "utf8");

  const notice = path.join(root, "THIRD_PARTY_NOTICES.md");
  if (await stat(notice).then(() => true, () => false)) {
    await copyFile(notice, path.join(dist, "THIRD_PARTY_NOTICES.md"));
  }

  const js = await stat(path.join(dist, "app.js"));
  const css = await stat(path.join(dist, "app.css"));
  console.log(`build ok: dist/app.js ${js.size} bytes, dist/app.css ${css.size} bytes`);
}

await build();
