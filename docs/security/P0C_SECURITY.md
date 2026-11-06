# Security model of the P0-C workbench

This page exists so nobody mistakes the current containment for something it is not.

## What the desktop shell can do

- The webview has exactly one capability set, `researchforge-default`, which grants
  `core:default` and nothing else: no shell, no filesystem, no HTTP, no clipboard-write.
- All data comes through eleven `#[tauri::command]` functions. Every path argument is
  resolved with `fs::canonicalize` and must still be under the configured workspaces root
  (`workspace::safe_join`); run ids must match `[A-Za-z0-9._-]{1,64}`.
- Preview reads are capped (8 MiB binary, 256 KiB text, 200 CSV rows) so a huge artefact
  cannot freeze the UI.
- The window's CSP is `default-src 'self'`, `script-src 'self'`, `connect-src 'self' ipc:`;
  there is no `unsafe-eval` and no remote origin.

## The local IPC service (sidecar)

| Property | Implementation |
|---|---|
| Bind address | `127.0.0.1` only — a non-loopback bind is refused at startup |
| Port | chosen by the OS (`bind(("127.0.0.1", 0))`) |
| Authentication | 64-hex token generated per launch (`getrandom`), kept in process memory, sent as `X-RF-Token`, compared with `hmac.compare_digest` |
| Browser requests | any request carrying `Origin` or `Sec-Fetch-Site` is rejected with `403`, even with a valid token (a local web page must not be able to reach it) |
| Surface | 8 read routes plus history writes; there is **no** command-execution route (`/v1/shell` → `404`) |
| Body limit | 256 KiB |
| Lifetime | spawned by the shell at startup, killed (`taskkill /T`) on `WM_CLOSE` and on app exit |

Negative tests: `tests/security/test_sidecar_auth.py` (9 tests, all passing).

## What is **not** protected

The runtime that P0-B proved out executes model-chosen commands with the user's own
privileges. P0-C adds **no sandbox**: a reduced-write directory is a convenience boundary,
not malware isolation. Concretely:

1. A malicious command that the agent runs can read anything the user can read.
2. The workspace path check protects the *UI* from reading outside the root; it does not
   constrain a process the agent already started.
3. Secrets handed to the runtime are process environment variables. P0-B proved they stay
   out of the logs, but any process the agent starts inherits them. P1 must move credentials
   behind a broker before live execution ships.

## Residual risks accepted for P0-C

| Risk | Why it is acceptable now | What removes it |
|---|---|---|
| Replay build embeds recorded workspace paths (`apps/web/src/sample.json`) | Local-only build artefact, never published | Scrub before any distribution |
| Window geometry and history stored unencrypted in SQLite | No secrets, single-user desktop | OS keychain if it ever holds tokens |
| Sidecar runs the user's Python interpreter | Same trust domain | Bundle a signed interpreter with the installer (P7) |
| `lmnr-claude-code-proxy` is proprietary | Not redistributed, development use only | Licence decision before packaging (BLOCK-2) |
