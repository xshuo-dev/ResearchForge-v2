# RC21.4 — Python Execution Security

Date: 2026-12-01
Status: **PARTIAL** (honest boundary, not a sandbox claim)

## 1. What the executor does

`runtime/thesis/data_analysis.py` runs user analysis code as:

```
sys.executable -I <analysis_runner.py>
  cwd   = per-run directory
  env   = os.environ minus any key containing KEY/TOKEN/SECRET/PASSWORD/CREDENTIAL
  timeout = caller-supplied (default 30 s)
```

`-I` also ignores `PYTHONPATH` and user site-packages.

## 2. Measured behaviour

`tests/integration/test_rc21_python_execution_boundary.py` — **5 passed**:

| Check | Result |
|---|---|
| `RF_TEST_API_KEY` visible in child | **no** (stripped) |
| `PYTHONPATH` module importable in child | **no** (`BLOCKED`) |
| `time.sleep(10)` with timeout 1 s | status `timeout`, stderr "timed out" |
| write outside the run directory | **succeeds** (no filesystem confinement) |
| outbound TCP to `api.crossref.org:443` | **succeeds** (no network namespace) |

The last two are recorded as findings, not as passing security properties.

## 3. Threat model

| Threat | Current mitigation | Residual risk |
|---|---|---|
| Credential theft from env | env scrubbing | secrets in files on disk remain readable |
| Runaway CPU/time | timeout + process kill | no CPU quota; a fork bomb is not contained |
| Memory exhaustion | none | can exhaust host RAM |
| Filesystem tampering | none | can read/write anywhere the user can |
| Network exfiltration | none | unrestricted egress |
| Privilege escalation | runs as the desktop user | same-user access only |

Note: in *this* build environment the Python interpreter itself is additionally confined to
`E:\ResearchForge` by the host sandbox. That is an artefact of the development machine, **not**
a product guarantee, and must not be cited as one.

## 4. Why no OS sandbox yet

A real sandbox needs one of: Windows AppContainer/job object with restricted token, a WSL2
container, or a VM. Each changes installation and compatibility requirements, so it requires an
explicit product decision rather than a silent dependency. None was installed in this task.

## 5. Verdict

**PARTIAL.** Credential hygiene and timeouts are real and tested. OS-level isolation is absent
and documented. The UI must not describe analysis execution as "sandboxed".
