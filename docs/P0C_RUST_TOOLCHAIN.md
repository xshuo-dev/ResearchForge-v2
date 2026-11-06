# Windows toolchain for the desktop shell (P0C-02)

Everything here is inside the repository so it can be deleted without touching the machine,
the user profile, or any existing toolchain.

## What is installed

| Item | Version | Where |
|---|---|---|
| rustc | `1.99.1 (58cf8f9c3 2026-10-13)` | `E:\ResearchForge\.tools\rustup` + `.tools\cargo\bin` |
| cargo | `1.99.1 (5f94df478 2026-08-27)` | same |
| Host target | `x86_64-pc-windows-msvc` | `rustup show` |
| `tauri` crate | `2.12.5` | resolved by `apps/desktop/src-tauri/Cargo.lock` |
| WebView2 runtime | `156.0.4314.58` (system, pre-existing) | `%ProgramFiles(x86)%\Microsoft\EdgeWebView` |
| MSVC | Visual Studio 2022 Community (pre-existing) | `C:\Program Files\Microsoft Visual Studio\2022\Community` |

Evidence: `evidence/rust_toolchain.json`.

## What is intentionally *not* installed

- **`@tauri-apps/cli` / `cargo tauri`**: the CLI spawns `cargo`, and this shell cannot spawn
  child processes from Node (`spawn EPERM`). Installing a CLI that cannot run would only
  create the illusion of readiness, so the build calls `cargo` directly. Everything the CLI
  does for a build (`custom-protocol` feature, `frontendDist`, icon/resources) is configured
  explicitly in `Cargo.toml` / `tauri.conf.json`.
- **System-wide `PATH` changes**: `RUSTUP_HOME`/`CARGO_HOME` are set by
  `apps/desktop/scripts/dev-env.ps1` at build time. Without them rustup tries to create
  `C:\Users\<user>\.rustup` and fails with `os error 5` in a constrained shell.

## Reproduce the toolchain

```powershell
# download (Python TLS works here; schannel/curl does not)
python -c "import urllib.request;urllib.request.urlretrieve('https://static.rust-lang.org/dist/channel-rust-stable.toml')" # probe only
.\.venv\Scripts\python.exe - <<'PY'
import urllib.request
urllib.request.urlretrieve('https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/rustup-init.exe', '.tools/rustup-init.exe')
PY

$env:RUSTUP_HOME="E:\ResearchForge\.tools\rustup"
$env:CARGO_HOME="E:\ResearchForge\.tools\cargo"
$env:RUSTUP_DIST_SERVER="https://rsproxy.cn"
$env:RUSTUP_UPDATE_ROOT="https://rsproxy.cn/rustup"
.tools\rustup-init.exe -y --no-modify-path --default-host x86_64-pc-windows-msvc `
  --default-toolchain stable-x86_64-pc-windows-msvc --profile minimal
```

Mirror choice: the official CDN stalled at a 0-byte `.partial` for 25 minutes on this
network; `rsproxy.cn` finished in one pass. The failed attempt is recorded in the P0-C v5
notes — no silent retries, no stack change.

## Cargo network

`cargo` uses libcurl + SChannel on Windows and cannot acquire credentials in this shell
(`SEC_E_NO_CREDENTIALS`), so `apps/desktop/src-tauri/.cargo/config.toml` points at a local
plaintext sparse-registry proxy (`scripts/local_registry_proxy.py`) that speaks TLS with
Python. It is a build-time convenience: the *product* is unaffected, and on a normal
developer machine the file can be deleted and `cargo` will use crates.io directly.

## Uninstall

Delete `E:\ResearchForge\.tools\` — nothing outside that directory was modified.
