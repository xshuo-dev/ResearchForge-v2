//! Local Python sidecar: loopback HTTP bound to an ephemeral port, guarded by a
//! per-launch token.
//!
//! Rules this module is responsible for (P0C-07):
//!   * the token is generated here, held only in memory plus the child's
//!     environment, never written to disk and never logged;
//!   * the child binds `127.0.0.1` only and picks its own port; we read the port
//!     from its first stdout line (`{"ready":true,"port":N,...}`);
//!   * the shell refuses to talk to anything but that port, and the sidecar
//!     refuses browser-originated requests on its own side too;
//!   * shutdown kills the whole process tree (`taskkill /T /F` on Windows) so a
//!     crashing UI cannot leave an orphaned Python process behind (P0C-14).

use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpStream;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

use serde_json::{json, Value};

use crate::runtime::PythonRuntime;

const READY_TIMEOUT: Duration = Duration::from_secs(25);
const REQUEST_TIMEOUT: Duration = Duration::from_secs(20);
const MAX_RESPONSE: usize = 32 * 1024 * 1024;

pub struct Sidecar {
    child: Child,
    pub port: u16,
    pub pid: u32,
    pub python: PathBuf,
    pub python_version: String,
    pub source: String,
    pub packaged: bool,
    pub repo: PathBuf,
    pub ready_ms: u64,
    token: String,
}

fn hex_token() -> Result<String, String> {
    let mut bytes = [0u8; 32];
    getrandom::getrandom(&mut bytes).map_err(|err| format!("token generation failed: {err}"))?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

impl Sidecar {
    pub fn spawn(workspaces: &Path, state_dir: &Path, runtime: &PythonRuntime) -> Result<Self, String> {
        let token = hex_token()?;
        let python = runtime.python.clone();
        let repo = runtime.repo.clone();
        let started = Instant::now();
        std::fs::create_dir_all(state_dir)
            .map_err(|err| format!("cannot create sidecar state dir {state_dir:?}: {err}"))?;

        let mut command = Command::new(&python);
        command
            .arg("-m")
            .arg("runtime.sidecar")
            .arg("--workspaces")
            .arg(workspaces)
            .arg("--state-dir")
            .arg(state_dir)
            .arg("--parent-pid")
            .arg(std::process::id().to_string())
            .current_dir(&repo)
            .env("RF_SIDECAR_TOKEN", &token)
            .env("PYTHONPATH", &repo)
            .env("PYTHONNOUSERSITE", "1")
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUTF8", "1")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        #[cfg(windows)]
        {
            // Keep the console window out of the desktop app's face.
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x0800_0000);
        }

        let mut child = command.spawn().map_err(|err| {
            format!(
                "cannot start the sidecar with {} ({} {}): {err}",
                python.display(),
                runtime.source,
                runtime.version
            )
        })?;
        let pid = child.id();
        let stdout = child.stdout.take().ok_or("sidecar stdout unavailable")?;
        let mut reader = BufReader::new(stdout);

        let mut line = String::new();
        let deadline = Instant::now() + READY_TIMEOUT;
        while Instant::now() < deadline {
            line.clear();
            if reader.read_line(&mut line).unwrap_or(0) == 0 {
                break;
            }
            if let Ok(ticket) = serde_json::from_str::<Value>(line.trim()) {
                if ticket.get("ready").and_then(Value::as_bool) == Some(true) {
                    let port = ticket
                        .get("port")
                        .and_then(Value::as_u64)
                        .ok_or("sidecar ticket has no port")? as u16;
                    return Ok(Sidecar {
                        child,
                        port,
                        pid,
                        python: python.clone(),
                        python_version: runtime.version.clone(),
                        source: runtime.source.to_string(),
                        packaged: runtime.packaged,
                        repo: repo.clone(),
                        ready_ms: started.elapsed().as_millis() as u64,
                        token,
                    });
                }
            }
        }

        let mut stderr = String::new();
        if let Some(mut handle) = child.stderr.take() {
            let _ = handle.read_to_string(&mut stderr);
        }
        let exit = child.try_wait().ok().flatten();
        let _ = child.kill();
        let _ = child.wait();
        let exit_note = match exit {
            Some(status) => format!("exit code {status}"),
            None => "still running when the ready timeout expired".to_string(),
        };
        // A launch failure has to name the interpreter, the missing module and the
        // exit status: "startup failed" alone is what made the 0.1.0 report useless.
        Err(format!(
            "sidecar did not become ready within {READY_TIMEOUT:?} ({exit_note}); python: {} ({} {}); \
             PYTHONPATH: {}; stderr: {}",
            python.display(),
            runtime.source,
            runtime.version,
            repo.display(),
            if stderr.trim().is_empty() {
                "<empty: the process printed nothing>"
            } else {
                stderr.trim()
            }
        ))
    }

    fn base(&self) -> String {
        format!("http://127.0.0.1:{}", self.port)
    }

    /// Minimal HTTP/1.1 request over loopback. Deliberately no TLS, no redirects,
    /// no proxies: the peer is a process this shell started.
    pub fn request(&self, method: &str, path: &str, body: Option<&Value>) -> Result<Value, String> {
        let payload = match body {
            Some(value) => serde_json::to_vec(value).map_err(|err| err.to_string())?,
            None => Vec::new(),
        };
        let mut request = format!(
            "{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nX-RF-Token: {}\r\nConnection: close\r\nAccept: application/json\r\n",
            self.port, self.token
        );
        if !payload.is_empty() {
            request.push_str(&format!(
                "Content-Type: application/json\r\nContent-Length: {}\r\n",
                payload.len()
            ));
        }
        request.push_str("\r\n");

        let mut stream = TcpStream::connect(("127.0.0.1", self.port))
            .map_err(|err| format!("cannot reach sidecar on 127.0.0.1:{}: {err}", self.port))?;
        stream
            .set_read_timeout(Some(REQUEST_TIMEOUT))
            .and_then(|_| stream.set_write_timeout(Some(REQUEST_TIMEOUT)))
            .map_err(|err| err.to_string())?;
        stream.write_all(request.as_bytes()).map_err(|err| err.to_string())?;
        stream.write_all(&payload).map_err(|err| err.to_string())?;
        stream.flush().ok();

        let mut raw = Vec::new();
        std::io::Read::by_ref(&mut stream)
            .take(MAX_RESPONSE as u64)
            .read_to_end(&mut raw)
            .map_err(|err| err.to_string())?;
        let split = raw
            .windows(4)
            .position(|window| window == b"\r\n\r\n")
            .ok_or("malformed sidecar response (no header terminator)")?;
        let head = String::from_utf8_lossy(&raw[..split]).to_string();
        let body = &raw[split + 4..];
        let status = head
            .lines()
            .next()
            .and_then(|line| line.split_whitespace().nth(1))
            .and_then(|code| code.parse::<u16>().ok())
            .ok_or_else(|| format!("malformed sidecar status line: {head}"))?;
        let text = String::from_utf8_lossy(body).to_string();
        if (200..300).contains(&status) {
            serde_json::from_str(&text).map_err(|err| format!("bad sidecar json: {err}: {text}"))
        } else {
            Err(format!("sidecar {status}: {text}"))
        }
    }

    pub fn describe(&self) -> Value {
        json!({
            "port": self.port,
            "pid": self.pid,
            "python": self.python.display().to_string(),
            "pythonVersion": self.python_version,
            "source": self.source,
            "packaged": self.packaged,
            "repo": self.repo.display().to_string(),
            "readyMs": self.ready_ms,
            "endpoint": self.base(),
            "auth": "per-launch token (in memory only)",
        })
    }

    /// The per-launch token. Only the SSE reader asks for a copy, and it never
    /// leaves the process.
    pub fn token(&self) -> String {
        self.token.clone()
    }

    /// Kill the sidecar and everything it started. Returns the PIDs we knew about.
    pub fn shutdown(&mut self) -> Vec<u32> {
        let pid = self.pid;
        #[cfg(windows)]
        let _ = Command::new("taskkill")
            .args(["/PID", &pid.to_string(), "/T", "/F"])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
        #[cfg(not(windows))]
        let _ = self.child.kill();
        let _ = self.child.wait();
        vec![pid]
    }
}

/// Open a streaming (SSE) request. The caller reads frames with [`read_frames`].
pub fn open_stream(port: u16, token: &str, path: &str) -> Result<std::net::TcpStream, String> {
    use std::io::Write;
    let mut stream = std::net::TcpStream::connect(("127.0.0.1", port))
        .map_err(|err| format!("cannot reach sidecar on 127.0.0.1:{port}: {err}"))?;
    let request = format!(
        "GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-RF-Token: {token}\r\nAccept: text/event-stream\r\nConnection: close\r\n\r\n"
    );
    stream
        .write_all(request.as_bytes())
        .map_err(|err| format!("cannot write stream request: {err}"))?;
    stream
        .flush()
        .map_err(|err| format!("cannot flush stream request: {err}"))?;
    Ok(stream)
}

/// Read SSE frames until the stream ends, handing every `data:` payload to
/// `on_event`. Returns `Ok(())` when the server closed the stream.
pub fn read_frames(
    stream: &mut std::net::TcpStream,
    on_event: &mut dyn FnMut(serde_json::Value),
) -> Result<(), String> {
    use std::io::{BufRead, BufReader};
    let reader = BufReader::new(stream);
    let mut in_body = false;
    for line in reader.lines() {
        let line = line.map_err(|err| format!("stream read failed: {err}"))?;
        if !in_body {
            if line.is_empty() {
                in_body = true;
            }
            continue;
        }
        let trimmed = line.trim_end_matches('\r');
        if let Some(payload) = trimmed.strip_prefix("data: ") {
            if let Ok(value) = serde_json::from_str::<serde_json::Value>(payload) {
                on_event(value);
            }
        }
    }
    Ok(())
}
