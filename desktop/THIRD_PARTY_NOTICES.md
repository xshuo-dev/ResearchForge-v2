# ResearchForge Desktop — third-party notices (frontend bundle)

The shipped browser bundle (`dist/app.js`) contains only these packages:

| package | version | licence | project |
|---|---|---|---|
| react | 18.3.1 | MIT | https://reactjs.org/ |
| react-dom | 18.3.1 | MIT | https://reactjs.org/ |
| scheduler | 0.23.2 | MIT | https://reactjs.org/ |
| @tauri-apps/api | 2.12.4 | Apache-2.0 OR MIT | https://github.com/tauri-apps/tauri |

Build-only tooling (Rollup, TypeScript, the Rollup plugins, `@tauri-apps/cli`,
`vite`, `esbuild-wasm`) is not redistributed inside the bundle and is listed in
`desktop/package.json` under `devDependencies`.

The Rust side is linked from `desktop/src-tauri/Cargo.lock` (Tauri itself is
`Apache-2.0 OR MIT`). The Python runtime inventory — 200 packages with licence
metadata — is audited in `docs/P0_dependency_audit.md` and
`evidence/p0a_licenses.json`; that audit also flags `lmnr-claude-code-proxy`
(`LicenseRef-Proprietary`) as a commercial-distribution blocker.
