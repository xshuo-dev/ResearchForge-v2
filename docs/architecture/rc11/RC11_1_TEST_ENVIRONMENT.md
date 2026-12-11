# RC11.1 — Test Environment Recovery

**Status:** PASS
**Executed:** 2026-11-28 (Asia/Shanghai)

## 1. Problem

The previous RC11.0 audit found that the system Python (`C:\Users\<user>\AppData\Local\Programs\Python\Python313\python.exe`, Python 3.13.0) could not import four packages, causing ~150 test failures/errors:

| Package | Import error | Tests affected |
|---|---|---|
| `matplotlib` | `ModuleNotFoundError` | `test_research_stage.py::test_plot_groups_writes_a_real_png` |
| `langgraph.checkpoint.sqlite` | `ModuleNotFoundError` | 4 workflow tests in `test_research_stage.py` + `test_research_e2e.py` |
| `platformdirs` | `ModuleNotFoundError` | entire `tests/cloud/*` suite (140 errors) |
| `reportlab` | `ModuleNotFoundError` | PDF unit + integration collection errors |

## 2. Investigation

### 2.1 Dependency declarations

Main line has **no `pyproject.toml`**. The sole dependency declaration is:

- `requirements.lock.txt` (4877 bytes) — **Python 3.12.14**

All four missing packages **are declared** in `requirements.lock.txt`:

| Line | Entry |
|---|---|
| 101 | `langgraph==1.2.20` |
| 102 | `langgraph-checkpoint==4.3.1` |
| 103 | `langgraph-checkpoint-sqlite==3.1.3` |
| 116 | `matplotlib==3.11.0` |
| 149 | `platformdirs==4.14.5` |
| 186 | `reportlab==5.1.0` |

Also declared and important for RC11.3:

| Line | Entry |
|---|---|
| 1 | `agent-client-protocol==0.12.1` |

**Conclusion:** the failures were **not** missing dependency declarations. They were a **wrong interpreter** being used to run the tests — the system Python 3.13 lacks the lockfile's packages, while the project's own `.venv` (Python 3.12.14) has them fully installed.

### 2.2 Existing virtual environment

`E:\ResearchForge\.venv` already exists and is complete. It was **created previously and left intact** — nothing was deleted or recreated.

`.venv\pyvenv.cfg`:

```
home = C:\Users\<user>\AppData\Roaming\uv\python\cpython-3.12.14-windows-x86_64-none
include-system-site-packages = false
version = 3.12.14
executable = C:\Users\<user>\AppData\Roaming\uv\python\cpython-3.12.14-windows-x86_64-none\python.exe
command = ...python.exe -m venv E:\ResearchForge\.venv
```

`.venv` is git-ignored (`.gitignore:18:.venv/`) and holds **234** installed distributions.

### 2.3 Installed versions (verified via `importlib.metadata`)

| Package | Version | Source |
|---|---|---|
| Python | **3.12.14** | `.venv` (uv-managed interpreter) |
| matplotlib | 3.11.0 | `requirements.lock.txt:116` |
| platformdirs | 4.14.5 | `requirements.lock.txt:149` |
| reportlab | 5.1.0 | `requirements.lock.txt:186` |
| langgraph | 1.2.20 | `requirements.lock.txt:101` |
| langgraph-checkpoint | 4.3.1 | `requirements.lock.txt:102` |
| langgraph-checkpoint-sqlite | 3.1.3 | `requirements.lock.txt:103` |
| **agent-client-protocol** | **0.12.1** | `requirements.lock.txt:1` |
| openhands-sdk | 1.60.1 | `.venv` |
| pytest | 8.4.2 | `.venv` |

**No package was installed, upgraded, or modified during RC11.1.** Versions match the lockfile exactly.

## 3. Resolution

**No dependency changes were needed.** The correct action was to run tests with the project's existing interpreter:

```
E:\ResearchForge\.venv\Scripts\python.exe -m pytest ...
```

rather than the system `python.exe`.

### 3.1 ACP SDK discovery (for RC11.3)

`agent-client-protocol` installs under the import name **`acp`**, not `agent_client_protocol`. Its API surface (verified against the installed 0.12.1):

- `acp.connect_to_agent(client, input_stream, output_stream, ...)` → `ClientSideConnection`
- `acp.spawn_agent_process(to_client, command, *args, env, cwd, transport_kwargs, ...)` → async iterator of `(ClientSideConnection, Process)`
- `acp.spawn_stdio_transport(command, ...)` → async iterator of `(StreamReader, StreamWriter, Process)`
- `acp.spawn_stdio_connection(handler, command, ...)` → async iterator

`ClientSideConnection` provides the full protocol surface required by RC11.3:

| Method | ACP operation |
|---|---|
| `initialize(protocol_version, client_capabilities, client_info)` | Initialize |
| `new_session(cwd, ...)` | Session New |
| `resume_session(session_id, cwd, ...)` | Session Resume |
| `load_session(cwd, session_id, ...)` | Session Load |
| `close_session(session_id)` | Session Close |
| `fork_session(session_id, cwd, ...)` | Session Fork |
| `list_sessions(cwd, cursor)` | Session List |
| `prompt(session_id, prompt)` | Prompt |
| `cancel(session_id)` | Cancel |
| `set_session_mode(session_id, mode_id)` | Session mode |
| `set_config_option(config_id, session_id, value)` | Config |
| `close()` | Transport close |

Schema types confirmed present: `InitializeRequest/Response`, `NewSessionRequest/Response`, `ResumeSessionResponse`, `LoadSessionRequest/Response`, `PromptRequest/Response`, `CancelNotification`, `SessionNotification`, `RequestPermissionRequest/Response`, `CreateTerminalRequest/Response`, `UpdateToolCall`, `ToolCallUpdate`-family helpers, `PROTOCOL_VERSION`.

**No protocol fields were invented.** RC11.3 will use only these SDK types.

## 4. Dependency Boundary: Core vs Optional

**Core (required for the product to run):** the lockfile's runtime set — `langgraph*`, `agent-client-protocol`, `openhands-sdk`, `fastapi`, `aiohttp`, `httpx`, etc.

**Optional / test-only:**

| Package | Boundary |
|---|---|
| `matplotlib` | Optional — used only by the research-stage plotting skill. The code already handles absence by raising a clear `SkillError`, so it degrades safely rather than crashing at import. |
| `reportlab` | Optional — used only for PDF generation in thesis/PDF tests. |
| `platformdirs` | **Declared core** in the lockfile, but only imported by `runtime/cloud/pg.py:37`; the cloud suite cannot run without it. |
| `langgraph.checkpoint.sqlite` | Declared core; required by the research workflow checkpointer. |

**Rule adopted for RC11:** run all acceptance tests under `.venv` so that every declared dependency is present. Report any environment gap honestly rather than marking it PASS.

## 5. Test Configuration

`pytest.ini`:

```ini
[pytest]
testpaths = tests
addopts = -p no:cacheprovider -p no:tmpdir
markers =
    realnetwork: calls a live external registry (Crossref/OpenAlex); skipped (BLOCKED) when unreachable
filterwarnings =
    ignore::DeprecationWarning
```

The `realnetwork` marker already exists and is the correct mechanism for separating live-network results from offline pass rates.

## 6. Actions Taken and Not Taken

**Taken:**
- Identified the wrong-interpreter root cause.
- Verified `.venv` completeness and recorded every version.
- Discovered and documented the `acp` SDK surface for RC11.3.

**Explicitly NOT taken (per the task's protection rules):**
- No `pip install` — no dependency was installed, upgraded, or removed.
- No `pyproject.toml` created.
- No `requirements.lock.txt` modification.
- No `.venv` recreation or deletion.
- No system Python modification.

## 7. Verdict

**PASS.** The test environment was already complete inside `.venv`. The earlier failures were caused by invoking the system Python 3.13 instead of the project's Python 3.12.14 virtualenv. A reproducible, complete baseline is now available — see `RC11_1_TEST_BASELINE.md`.
