# P0-A — Environment Baseline

- **Machine:** `<host>`, Windows 11 (kernel 10.0, **build 26200**), AMD64 / Intel64 Family 6 Model 183
- **Probed at:** 2026-11-06T18:07:48+08:00
- **Raw evidence:** [`evidence/p0a_environment.json`](../evidence/p0a_environment.json), [`evidence/p0a_probe_context_pwsh.json`](../evidence/p0a_probe_context_pwsh.json), [`evidence/p0a_licenses.json`](../evidence/p0a_licenses.json)
- **Probe script:** [`scripts/p0a_probe.py`](../scripts/p0a_probe.py)

Verification method — every row below was produced by an executed command whose
exit status and output are in the JSON evidence file. Nothing here is inferred
from documentation. Where a command could not run, the failure is recorded
instead of a value.

---

## 1. Operating system and hardware

| Item | Value | Note |
|---|---|---|
| OS build | 10.0.26200 | read via `RtlGetVersion` (WMI is blocked in this shell, see §6) |
| Architecture | x86_64 / AMD64 | `platform.machine` |
| CPU | Intel64 Family 6 Model 183, **24** logical processors | `NUMBER_OF_PROCESSORS` |
| Physical RAM | **15.78 GB** total, **2.31 GB** available, load **85 %** | `GlobalMemoryStatusEx` |
| Page file | 38.78 GB | |
| Disk C: | 300.0 GB, **61.86 GB free** (79.4 % used) | |
| Disk D: | 358.7 GB, 142.73 GB free | |
| Disk E: (project) | 195.3 GB, **137.63 GB free** (29.5 % used) | |
| Disk F: | 97.7 GB, 68.09 GB free | |

**Risk — memory.** 2.31 GB available at 85 % load is the tightest constraint
measured. It is sufficient for the audited workload (peak RSS of the SDK run was
well under 1 GB) but a research agent that runs a data-heavy Python inner script
concurrently with itself will hit the page file. This is a **capacity** finding,
not an incompatibility.

---

## 2. Language runtimes

| Runtime | Version | Path | Verdict |
|---|---|---|---|
| Python (default, `python`) | **3.13.0** | `C:\Users\<user>\AppData\Local\Programs\Python\Python313\python.exe` | works, **but not usable for Agent SDK** (`requires_python >=3.12` is satisfied, yet the wheel tag set we can resolve is cp312; see §3) |
| Python (`py -0p`) | **3.12.14** (Astral/uv build) | `C:\Users\<user>\AppData\Roaming\uv\python\cpython-3.12.14-windows-x86_64-none\python.exe` | **the runtime for P0-B** |
| Python (`py -0p`) | 3.10.21 | `...\uv\python\cpython-3.10.21-windows-x86_64-none\python.exe` | too old for `openhands-sdk` |
| `python3` shim | Windows Store alias | `...\WindowsApps\python3.EXE` | **exits 9009** (not a real interpreter) |
| Node.js | **v24.15.0** | `C:\Program Files\nodejs\node.EXE` | works |
| npm | **11.12.1** | `C:\Program Files\nodejs\npm.CMD` | works; emits a cosmetic `npm-prefix.js` stderr line |
| pnpm | **12.4.1** | `C:\Users\<user>\AppData\Roaming\npm\pnpm.CMD` | works |
| git | **2.56.0.windows.2** | DSH-bundled MSYS2 git | works |
| curl | 8.22.0 (Schannel) | DSH-bundled | binary works; **TLS handshake fails in this shell** (§6) |
| uv | 0.12.7 | `C:\Users\<user>\.local\bin\uv.EXE` | **unusable here** — see §5 |

### Rust / Tauri — **absent**

```
rustc       -> executable not on PATH
cargo       -> executable not on PATH
rustup      -> executable not on PATH
cargo tauri -> executable not on PATH
tauri       -> executable not on PATH
%USERPROFILE%\.cargo\bin -> does not exist
```

**This blocks P0-C (Tauri shell).** It is not fixed in this round: installing
the Rust toolchain is a multi-GB, network-heavy, machine-mutating operation that
the P0-A scope did not authorise, and the shell choice is exactly what
[ADR 0001](adr/0001-runtime-choice.md) has to decide first. Recorded as
`BLOCKED (environment)`, with the required action spelled out in the acceptance
report.

### Tauri prerequisites that *are* present

| Component | Status |
|---|---|
| WebView2 Runtime | **installed, 156.0.4314.58** — Tauri's WebView2 requirement is already met |
| MSVC toolchain | **Visual Studio 2022 Community** present (`C:\Program Files\Microsoft Visual Studio\2022\Community`, reported by `vswhere`) — the MSVC linker Rust needs is installed |

So the P0-C blocker is precisely "the Rust toolchain is missing", not "the
machine cannot build Tauri".

---

## 3. Python 3.12 virtual environment

`openhands-sdk` resolves against **CPython 3.12 / win_amd64** wheels. The
project venv is built from the 3.12.14 interpreter above:

```
E:\ResearchForge\.venv\Scripts\python.exe   -> Python 3.12.14
```

Creating it needed a workaround, because `ensurepip` fails in this shell:

- `python -m venv .venv` → `ensurepip` step raises `WinError 5`, but the venv
  directory structure is created anyway.
- Fix applied: copy `pip` + `pip-24.2.dist-info` from the Python 3.13 install
  into `.venv\Lib\site-packages\`, after which
  `.venv\Scripts\python.exe -m pip --version` reports `pip 24.2`.

`pip install` from the network **also** fails here, because pip's PEP 658
metadata sidecar files land in a `.tmp\pip-unpack-*` directory this sandbox then
refuses to touch:

```
ERROR: Could not install packages due to an OSError: [Errno 13] Permission denied:
'E:\ResearchForge\.tmp\pip-unpack-...\six-1.17.0-py2.py3-none-any.whl.metadata'
```

The workaround that does work — and that became a P0-A deliverable in its own
right — is a fully offline install:

1. [`scripts/fetch_wheels.py`](../scripts/fetch_wheels.py) resolves the whole
   dependency closure against the PyPI JSON API with `urllib` (no pip, no
   subprocess pipes) and downloads every wheel into `.wheels/`, recording
   sha256 + licence metadata + `requires_python` for each one.
2. `pip install --no-index --find-links=.wheels ...` installs from that local
   directory.

Result: **200 packages resolved, 0 unresolved**, installed offline. Details and
the licence review are in [`P0_dependency_audit.md`](P0_dependency_audit.md).

---

## 4. Network reachability (from Python, which is the channel that matters)

| Endpoint | HTTP status | Meaning |
|---|---|---|
| `https://pypi.org/simple/openhands-sdk/` | **200** | package index reachable |
| `https://pypi.org/pypi/openhands-sdk/json` | **200** | metadata reachable |
| `https://registry.npmjs.org/` | **200** | npm reachable |
| `https://api.deepseek.com/` | **401** | TLS OK, endpoint reachable (401 is expected without a key) |

The model API itself was probed separately and is covered in
[`P0_real_execution.md`](P0_real_execution.md) §2.

---

## 5. Dependency-manager compatibility

| Tool | Verdict | Evidence |
|---|---|---|
| `uv` | **unusable in this shell** | `uv venv` → `Failed to initialize cache at C:\Users\<user>\AppData\Local\uv\cache …: 拒绝访问`; with `UV_CACHE_DIR` set it fails on `…\uv\python\.lock: 拒绝访问`; with `UV_PYTHON_INSTALL_DIR` set it downloads an interpreter and then fails at `Failed to query Python interpreter …: 拒绝访问` (uv queries interpreters through pipes). |
| `pip` (network) | **fails** | PEP 658 metadata unpack directory is unwritable (see §3). |
| `pip` (offline, `--no-index --find-links`) | **works** | this is the supported path for this machine profile. |
| `npm` / `pnpm` | works | not exercised further in P0-A/P0-B. |

The user-level `pip.ini` points at `https://pypi.tuna.tsinghua.edu.cn/simple`,
which answers **403**; every fetch that succeeded used `https://pypi.org/simple`
explicitly. Do not rely on the machine's configured index.

---

## 6. Execution-context caveat that shaped the whole audit

`E:\ResearchForge` carries this ACL (from `icacls`):

```
Everyone:(CI)(DENY)(DC)
S-1-4-392657423-725235154:(OI)(CI)(W,D,DC)      <- harness capability SID
<host>\<user>:(WO,S)
Mandatory Label\Low Mandatory Level:(OI)(CI)(NW)
```

The **`ops_bash` (MSYS2 bash) executor runs at Low mandatory integrity level**,
and that has real consequences:

| Operation | `ops_bash` executor | `pwsh` executor |
|---|---|---|
| `os.pipe()` | `PermissionError: [WinError 5]` | **ok** |
| `subprocess.run(..., capture_output=True)` | `PermissionError: [WinError 5]` | **`rc=0, stdout='PROBE'`** |
| `subprocess.run(..., stdout=<file>)` | ok | ok |
| `Get-CimInstance Win32_*` | access denied | (not used) |
| `curl` (Schannel) | `SEC_E_NO_CREDENTIALS (0x8009030e)` | (not used) |
| `whoami /all` (MSYS2 build) | `NtSetInformationToken … 0xC0000022`, fatal | ok (`whoami /all` reports `Low Mandatory Level`) |

Both contexts are recorded in
[`evidence/p0a_probe_context_pwsh.json`](../evidence/p0a_probe_context_pwsh.json)
(`executor_context: "pwsh"`, `os_pipe: "ok"`,
`subprocess_capture: "rc=0 stdout='PROBE'"`).

**Consequence for the audit:** P0-B was executed through `pwsh`, i.e. with a
normal-integrity token — which is also the context a real end user's ResearchForge
process would have. The Low-IL behaviour of `ops_bash` is a property of *this
audit harness*, **not** of Windows or of the OpenHands SDK, and it must not be
reported as a product defect. This distinction matters: run under `ops_bash`,
the OpenHands terminal executor fails with
`RuntimeError: PowerShell is not available on this system`, which would have
looked like a platform incompatibility when it is actually the audit shell
swallowing `PermissionError` inside
`openhands/tools/terminal/terminal/factory.py:26-72`.

Conclusions that survive the caveat:

- Every genuine incompatibility found in P0-A/P0-B is listed in
  [`P0_dependency_audit.md`](P0_dependency_audit.md) with its evidence.
- The Low-IL constraints are recorded here so a future run on this machine can
  recognise them immediately instead of rediscovering them.

---

## 7. Summary for the runtime decision

| Question | Answer |
|---|---|
| Can a real Python 3.12 runtime be provisioned offline? | **Yes** — reproducible from `.wheels/`, 200 packages, verified install |
| Can Node.js host the desktop UI? | **Yes** — v24.15.0 + pnpm 12.4.1 |
| Can Tauri be built today? | **No** — Rust toolchain absent (WebView2 + MSVC already present) |
| Is the model API reachable from this machine? | **Yes today, quota-limited** — see `P0_real_execution.md` §2 |

These four answers are the input to [ADR 0001](adr/0001-runtime-choice.md).
