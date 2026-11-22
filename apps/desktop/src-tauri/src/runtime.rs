//! Where the Python runtime comes from.
//!
//! A shipping build must run the interpreter that travels with it. The rules are:
//!
//! * a release build prefers `<install>/python/python.exe` and never falls back to
//!   whatever `python` happens to be on `PATH` - a silently different interpreter
//!   is how "works on my machine" turns into a support ticket;
//! * a development build may use `RF_PYTHON`, the repository virtualenv, and only
//!   as the last resort the interpreter on `PATH`;
//! * an explicit `RF_PYTHON` always wins, because gates and portable installs need
//!   to pin the interpreter without rebuilding the shell.
//!
//! Every attempt is recorded so the diagnostics panel can show the exact path,
//! version and rejection reason instead of a generic failure.

use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use serde_json::{json, Value};

const PROBE_TIMEOUT: Duration = Duration::from_secs(20);
const MAX_ANCESTORS: usize = 8;

#[derive(Clone, Debug)]
pub struct PythonRuntime {
    pub python: PathBuf,
    pub version: String,
    /// "override" | "packaged" | "repository" | "path"
    pub source: &'static str,
    /// Directory placed on `PYTHONPATH`; it must contain `runtime/sidecar/`.
    pub repo: PathBuf,
    pub packaged: bool,
    pub attempts: Vec<Value>,
}

impl PythonRuntime {
    pub fn describe(&self) -> Value {
        json!({
            "pythonPath": self.python.display().to_string(),
            "pythonVersion": self.version,
            "source": self.source,
            "packaged": self.packaged,
            "repo": self.repo.display().to_string(),
            "attempts": self.attempts,
        })
    }
}

fn has_sidecar_package(dir: &Path) -> bool {
    dir.join("runtime").join("sidecar").join("__init__.py").is_file()
}

fn probe(python: &Path) -> Result<String, String> {
    if !python.is_file() {
        return Err("not a file".to_string());
    }
    let mut command = Command::new(python);
    command
        .arg("-I")
        .arg("-c")
        .arg("import sys;print(sys.version.split()[0])")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000);
    }
    let mut child = command.spawn().map_err(|err| format!("cannot run: {err}"))?;
    let deadline = Instant::now() + PROBE_TIMEOUT;
    loop {
        match child.try_wait() {
            Ok(Some(status)) => {
                let output = child.wait_with_output().map_err(|err| err.to_string())?;
                if !status.success() {
                    let stderr = String::from_utf8_lossy(&output.stderr);
                    return Err(format!("exited {status}: {}", stderr.trim()));
                }
                let text = String::from_utf8_lossy(&output.stdout).trim().to_string();
                if text.is_empty() {
                    return Err("printed no version".to_string());
                }
                return Ok(text);
            }
            Ok(None) if Instant::now() > deadline => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!("did not answer within {PROBE_TIMEOUT:?}"));
            }
            Ok(None) => std::thread::sleep(Duration::from_millis(50)),
            Err(err) => return Err(err.to_string()),
        }
    }
}

/// Directories that might hold `runtime/` (the Python package tree).
pub fn repo_candidates(exe_dir: &Path, cwd: &Path) -> Vec<PathBuf> {
    let mut seen: Vec<PathBuf> = Vec::new();
    let mut push = |path: PathBuf| {
        if !seen.iter().any(|item| item == &path) {
            seen.push(path);
        }
    };
    push(exe_dir.to_path_buf());
    let mut cursor = Some(exe_dir);
    for _ in 0..MAX_ANCESTORS {
        cursor = cursor.and_then(Path::parent);
        match cursor {
            Some(parent) => push(parent.to_path_buf()),
            None => break,
        }
    }
    push(cwd.to_path_buf());
    let mut cursor = Some(cwd);
    for _ in 0..MAX_ANCESTORS {
        cursor = cursor.and_then(Path::parent);
        match cursor {
            Some(parent) => push(parent.to_path_buf()),
            None => break,
        }
    }
    seen
}

fn venv_python(repo: &Path) -> PathBuf {
    if cfg!(windows) {
        repo.join(".venv").join("Scripts").join("python.exe")
    } else {
        repo.join(".venv").join("bin").join("python3")
    }
}

fn path_python_name() -> &'static str {
    if cfg!(windows) {
        "python"
    } else {
        "python3"
    }
}

/// Resolve the interpreter. `Err` means the shell can run, but the sidecar cannot.
pub fn locate(exe_dir: &Path, cwd: &Path) -> Result<PythonRuntime, String> {
    let mut attempts: Vec<Value> = Vec::new();
    let repos = repo_candidates(exe_dir, cwd);
    let repo_with_package = repos.iter().find(|dir| has_sidecar_package(dir)).cloned();

    // 1. explicit override (gates, portable installs, support).
    if let Ok(raw) = std::env::var("RF_PYTHON") {
        let trimmed = raw.trim();
        if !trimmed.is_empty() {
            let python = PathBuf::from(trimmed);
            match probe(&python) {
                Ok(version) => {
                    let repo = std::env::var("RF_PYTHON_ROOT")
                        .ok()
                        .map(PathBuf::from)
                        .or_else(|| repo_with_package.clone())
                        .unwrap_or_else(|| cwd.to_path_buf());
                    attempts.push(json!({"source": "override", "python": trimmed, "ok": true}));
                    return Ok(PythonRuntime {
                        python,
                        version,
                        source: "override",
                        repo,
                        packaged: false,
                        attempts,
                    });
                }
                Err(err) => attempts.push(json!({"source": "override", "python": trimmed, "ok": false, "error": err})),
            }
        }
    }

    // 2. the interpreter that ships next to the executable.
    if let Some(repo) = repo_with_package.clone() {
        let python = repo.join("python").join(if cfg!(windows) { "python.exe" } else { "bin/python3" });
        match probe(&python) {
            Ok(version) => {
                attempts.push(json!({"source": "packaged", "python": python.display().to_string(), "ok": true}));
                return Ok(PythonRuntime {
                    python,
                    version,
                    source: "packaged",
                    repo,
                    packaged: true,
                    attempts,
                });
            }
            Err(err) => attempts.push(json!({
                "source": "packaged",
                "python": python.display().to_string(),
                "ok": false,
                "error": err,
            })),
        }
    }

    // 3. a source checkout keeps using the virtualenv it was built with. This is
    //    not a silent fallback: it only applies when the repository's Python
    //    package tree is present next to the executable.
    if let Some(repo) = repo_with_package.clone() {
        let python = venv_python(&repo);
        match probe(&python) {
            Ok(version) => {
                attempts.push(json!({"source": "repository", "python": python.display().to_string(), "ok": true}));
                return Ok(PythonRuntime {
                    python,
                    version,
                    source: "repository",
                    repo,
                    packaged: false,
                    attempts,
                });
            }
            Err(err) => attempts.push(json!({
                "source": "repository",
                "python": python.display().to_string(),
                "ok": false,
                "error": err,
            })),
        }
    }

    // 4. debug builds tolerate the interpreter on PATH so `cargo run` works.
    if cfg!(debug_assertions) {
        let name = path_python_name();
        match probe(Path::new(name)) {
            Ok(version) => {
                let repo = repo_with_package.clone().unwrap_or_else(|| cwd.to_path_buf());
                attempts.push(json!({"source": "path", "python": name, "ok": true}));
                return Ok(PythonRuntime {
                    python: PathBuf::from(name),
                    version,
                    source: "path",
                    repo,
                    packaged: false,
                    attempts,
                });
            }
            Err(err) => attempts.push(json!({"source": "path", "python": name, "ok": false, "error": err})),
        }
    }

    let message = format!(
        "no usable Python runtime: the packaged interpreter is missing and this build will not \
         fall back to PATH. Tried: {}",
        attempts
            .iter()
            .map(|item| item.to_string())
            .collect::<Vec<_>>()
            .join("; ")
    );
    Err(message)
}
