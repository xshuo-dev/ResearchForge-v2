//! Read-only access to ResearchForge run workspaces.
//!
//! Everything here is deliberately free of Tauri types so it can be unit tested
//! and driven from `--selftest` without a window. Every path coming from the
//! frontend is resolved through [`safe_join`], which refuses absolute paths,
//! parent traversal, drive-relative paths and anything that escapes the run
//! workspace after canonicalisation.

use std::fs;
use std::path::{Component, Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use serde::Serialize;
use serde_json::{json, Value};

const MAX_LIST_ENTRIES: usize = 600;
const MAX_LIST_DEPTH: usize = 6;
const MAX_TEXT_BYTES: u64 = 262_144;
const MAX_IMAGE_BYTES: u64 = 8_388_608;
const SKIP_DIRS: [&str; 5] = [".runtime", ".git", "node_modules", ".venv", "__pycache__"];

#[derive(serde::Deserialize, Serialize, Clone, Debug)]
pub struct RunInfo {
    pub id: String,
    pub workspace: String,
    pub records: usize,
    pub gapless: bool,
    pub task_id: Option<String>,
    pub state: String,
    pub bytes: u64,
    pub modified_ms: u64,
    pub artifacts: Vec<String>,
    pub event_types: Vec<String>,
    pub schema: Option<String>,
}

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

/// Render a path for the UI without the Windows verbatim prefix.
///
/// `fs::canonicalize` returns `\\?\E:\ResearchForge\...`; that prefix is an
/// implementation detail and looks broken in the sidebar, so strip it.
pub fn display_path(path: &Path) -> String {
    let text = path.to_string_lossy().to_string();
    if let Some(rest) = text.strip_prefix(r"\\?\UNC\") {
        return format!(r"\\{rest}");
    }
    if let Some(rest) = text.strip_prefix(r"\\?\") {
        return rest.to_string();
    }
    text
}

/// Reject anything that is not a single, ordinary relative path segment chain.
pub fn safe_rel(rel: &str) -> Result<PathBuf, String> {
    if rel.trim().is_empty() {
        return Err("empty path".into());
    }
    if rel.contains('\0') {
        return Err("path contains NUL".into());
    }
    let candidate = Path::new(rel);
    if candidate.is_absolute() {
        return Err(format!("absolute paths are refused: {rel}"));
    }
    let mut out = PathBuf::new();
    for component in candidate.components() {
        match component {
            Component::Normal(part) => out.push(part),
            Component::CurDir => {}
            Component::ParentDir => return Err(format!("parent traversal is refused: {rel}")),
            Component::RootDir | Component::Prefix(_) => {
                return Err(format!("rooted paths are refused: {rel}"))
            }
        }
    }
    if out.as_os_str().is_empty() {
        return Err(format!("path resolves to nothing: {rel}"));
    }
    Ok(out)
}

/// Join `rel` onto `base` and prove the result stays inside `base`.
pub fn safe_join(base: &Path, rel: &str) -> Result<PathBuf, String> {
    let rel = safe_rel(rel)?;
    let base_real = fs::canonicalize(base).map_err(|e| format!("cannot resolve base {base:?}: {e}"))?;
    let joined = base_real.join(&rel);
    let real = fs::canonicalize(&joined).map_err(|e| format!("cannot resolve {joined:?}: {e}"))?;
    if !real.starts_with(&base_real) {
        return Err(format!(
            "path escapes the workspace: {}",
            rel.to_string_lossy()
        ));
    }
    Ok(real)
}

fn valid_run_id(run_id: &str) -> Result<(), String> {
    if run_id.is_empty() || run_id.len() > 96 {
        return Err("invalid run id length".into());
    }
    if !run_id
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_' || c == '.')
    {
        return Err(format!("invalid characters in run id: {run_id}"));
    }
    if run_id.contains("..") {
        return Err("invalid run id".into());
    }
    Ok(())
}

pub fn run_dir(root: &Path, run_id: &str) -> Result<PathBuf, String> {
    valid_run_id(run_id)?;
    safe_join(root, run_id)
}

/// Parse one JSONL execution log. Returns the events plus a short summary.
pub fn parse_log(path: &Path) -> Result<(Vec<Value>, usize), String> {
    let text = fs::read_to_string(path).map_err(|e| format!("cannot read {path:?}: {e}"))?;
    let mut events = Vec::new();
    let mut unparseable = 0usize;
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        match serde_json::from_str::<Value>(line) {
            Ok(value) => events.push(value),
            Err(_) => unparseable += 1,
        }
    }
    Ok((events, unparseable))
}

fn derive_state(events: &[Value]) -> String {
    let mut state = "unknown";
    for event in events {
        match event.get("type").and_then(Value::as_str).unwrap_or("") {
            "task.created" | "task.started" | "task.input" => state = "running",
            "task.paused" | "task.interrupted" => state = "paused",
            "task.completed" => state = "completed",
            "task.failed" => state = "failed",
            "task.cancelled" => state = "cancelled",
            "task.cancellation_failed" => state = "failed_cancellation",
            _ => {}
        }
    }
    state.to_string()
}

pub fn list_runs(root: &Path) -> Result<Vec<RunInfo>, String> {
    if !root.is_dir() {
        return Err(format!("workspace root not found: {root:?}"));
    }
    let mut runs = Vec::new();
    let entries = fs::read_dir(root).map_err(|e| format!("cannot list {root:?}: {e}"))?;
    for entry in entries.flatten() {
        let path = entry.path();
        if !path.is_dir() {
            continue;
        }
        let log = path.join("execution.log");
        if !log.is_file() {
            continue;
        }
        let (events, _) = parse_log(&log).unwrap_or_default();
        let seqs: Vec<u64> = events
            .iter()
            .filter_map(|e| e.get("seq").and_then(Value::as_u64))
            .collect();
        let gapless = !seqs.is_empty() && seqs.iter().enumerate().all(|(i, s)| *s as usize == i + 1);
        let mut types: Vec<String> = Vec::new();
        for event in &events {
            if let Some(t) = event.get("type").and_then(Value::as_str) {
                if !types.iter().any(|x| x == t) {
                    types.push(t.to_string());
                }
            }
        }
        let schema = events
            .first()
            .and_then(|e| e.get("schema"))
            .and_then(Value::as_str)
            .map(str::to_string);
        let task_id = events
            .first()
            .and_then(|e| e.get("task_id"))
            .and_then(Value::as_str)
            .map(str::to_string);
        let modified_ms = fs::metadata(&log)
            .and_then(|m| m.modified())
            .ok()
            .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
            .map(|d| d.as_millis() as u64)
            .unwrap_or_else(now_ms);
        let artifacts = list_files(&path, root)
            .unwrap_or_default()
            .iter()
            .filter_map(|v| v.get("path").and_then(Value::as_str).map(str::to_string))
            .take(24)
            .collect();
        runs.push(RunInfo {
            id: entry.file_name().to_string_lossy().to_string(),
            workspace: display_path(&path),
            records: events.len(),
            gapless,
            task_id,
            state: derive_state(&events),
            bytes: fs::metadata(&log).map(|m| m.len()).unwrap_or(0),
            modified_ms,
            artifacts,
            event_types: types,
            schema,
        });
    }
    runs.sort_by(|a, b| b.modified_ms.cmp(&a.modified_ms));
    Ok(runs)
}

/// Walk a run workspace. `root` is the workspaces root used for containment.
pub fn list_files(dir: &Path, root: &Path) -> Result<Vec<Value>, String> {
    let mut out = Vec::new();
    walk(dir, dir, root, 0, &mut out)?;
    out.sort_by(|a, b| {
        let ad = a.get("isDir").and_then(Value::as_bool).unwrap_or(false);
        let bd = b.get("isDir").and_then(Value::as_bool).unwrap_or(false);
        bd.cmp(&ad).then_with(|| {
            a.get("path")
                .and_then(Value::as_str)
                .unwrap_or("")
                .cmp(b.get("path").and_then(Value::as_str).unwrap_or(""))
        })
    });
    Ok(out)
}

fn walk(base: &Path, dir: &Path, root: &Path, depth: usize, out: &mut Vec<Value>) -> Result<(), String> {
    if depth > MAX_LIST_DEPTH || out.len() >= MAX_LIST_ENTRIES {
        return Ok(());
    }
    let entries = match fs::read_dir(dir) {
        Ok(entries) => entries,
        Err(_) => return Ok(()),
    };
    for entry in entries.flatten() {
        if out.len() >= MAX_LIST_ENTRIES {
            return Ok(());
        }
        let path = entry.path();
        let name = entry.file_name().to_string_lossy().to_string();
        if path.is_dir() {
            if SKIP_DIRS.contains(&name.as_str()) {
                continue;
            }
            let rel = match path.strip_prefix(base) {
                Ok(rel) => rel.to_string_lossy().replace('\\', "/"),
                Err(_) => continue,
            };
            out.push(json!({"path": rel, "name": name, "isDir": true, "bytes": 0}));
            walk(base, &path, root, depth + 1, out)?;
        } else if path.is_file() {
            let rel = match path.strip_prefix(base) {
                Ok(rel) => rel.to_string_lossy().replace('\\', "/"),
                Err(_) => continue,
            };
            let bytes = fs::metadata(&path).map(|m| m.len()).unwrap_or(0);
            out.push(json!({"path": rel, "name": name, "isDir": false, "bytes": bytes}));
        }
    }
    let _ = root;
    Ok(())
}

fn split_csv_line(line: &str) -> Vec<String> {
    let mut fields = Vec::new();
    let mut current = String::new();
    let mut in_quotes = false;
    let mut chars = line.chars().peekable();
    while let Some(c) = chars.next() {
        match c {
            '"' if in_quotes && chars.peek() == Some(&'"') => {
                current.push('"');
                chars.next();
            }
            '"' => in_quotes = !in_quotes,
            ',' if !in_quotes => {
                fields.push(std::mem::take(&mut current));
            }
            _ => current.push(c),
        }
    }
    fields.push(current);
    fields
}

fn preview_csv(path: &Path, max_rows: usize) -> Result<Value, String> {
    let text = fs::read_to_string(path).map_err(|e| format!("cannot read {path:?}: {e}"))?;
    let mut rows = Vec::new();
    let mut total = 0usize;
    for line in text.lines() {
        if line.trim().is_empty() {
            continue;
        }
        total += 1;
        if rows.len() < max_rows + 1 {
            rows.push(split_csv_line(line));
        }
    }
    let columns = rows.first().cloned().unwrap_or_default();
    let body: Vec<Vec<String>> = rows.into_iter().skip(1).collect();
    let shown = body.len();
    Ok(json!({
        "kind": "table",
        "bytes": fs::metadata(path).map(|m| m.len()).unwrap_or(0),
        "columns": columns,
        "rows": body,
        "totalRows": total.saturating_sub(1),
        "shownRows": shown,
        "truncated": total.saturating_sub(1) > shown,
    }))
}

/// Read a file inside the run workspace and shape it for the preview pane.
pub fn preview(root: &Path, run_id: &str, rel: &str) -> Result<Value, String> {
    let dir = run_dir(root, run_id)?;
    let path = safe_join(&dir, rel)?;
    let meta = fs::metadata(&path).map_err(|e| format!("cannot stat {rel}: {e}"))?;
    if !meta.is_file() {
        return Err(format!("not a regular file: {rel}"));
    }
    let ext = path
        .extension()
        .map(|e| e.to_string_lossy().to_lowercase())
        .unwrap_or_default();
    let rel_out = rel.replace('\\', "/");
    match ext.as_str() {
        "csv" => preview_csv(&path, 200),
        "png" | "jpg" | "jpeg" | "gif" | "webp" => {
            if meta.len() > MAX_IMAGE_BYTES {
                return Err(format!("image too large to preview: {} bytes", meta.len()));
            }
            let bytes = fs::read(&path).map_err(|e| format!("cannot read {rel}: {e}"))?;
            use base64::engine::general_purpose::STANDARD;
            use base64::Engine as _;
            let mime = match ext.as_str() {
                "png" => "image/png",
                "gif" => "image/gif",
                "webp" => "image/webp",
                _ => "image/jpeg",
            };
            Ok(json!({
                "kind": "image",
                "path": rel_out,
                "mime": mime,
                "bytes": meta.len(),
                "dataUrl": format!("data:{mime};base64,{}", STANDARD.encode(bytes)),
            }))
        }
        _ => {
            if meta.len() > MAX_TEXT_BYTES {
                return Err(format!("file too large to preview as text: {} bytes", meta.len()));
            }
            let text = fs::read_to_string(&path).map_err(|e| format!("cannot read {rel}: {e}"))?;
            let kind = match ext.as_str() {
                "md" | "markdown" => "markdown",
                "py" => "code",
                "json" => "json",
                _ => "text",
            };
            Ok(json!({
                "kind": kind,
                "path": rel_out,
                "bytes": meta.len(),
                "language": match ext.as_str() {
                "py" => "python",
                "log" => "log",
                other => other,
            },
                "text": text,
            }))
        }
    }
}

/// Resolve the workspaces root, in priority order:
/// explicit override -> app config -> conventionally-placed directories.
pub fn resolve_root(override_root: Option<String>, config_root: Option<String>) -> Result<PathBuf, String> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Some(value) = override_root.or(config_root) {
        candidates.push(PathBuf::from(value));
    }
    if let Ok(env_root) = std::env::var("RF_WORKSPACES_ROOT") {
        candidates.push(PathBuf::from(env_root));
    }
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd.join("workspaces"));
        if let Some(parent) = cwd.parent() {
            candidates.push(parent.join("workspaces"));
            if let Some(grand) = parent.parent() {
                candidates.push(grand.join("workspaces"));
            }
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        let mut dir = exe.parent().map(Path::to_path_buf);
        for _ in 0..5 {
            if let Some(current) = dir.clone() {
                candidates.push(current.join("workspaces"));
                candidates.push(current.join("..").join("workspaces"));
                dir = current.parent().map(Path::to_path_buf);
            }
        }
    }
    for candidate in candidates {
        if candidate.is_dir() {
            if let Ok(real) = fs::canonicalize(&candidate) {
                return Ok(real);
            }
        }
    }
    Err("no workspaces directory found; set RF_WORKSPACES_ROOT".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refuses_parent_traversal() {
        assert!(safe_rel("../etc/passwd").is_err());
        assert!(safe_rel("a/../../b").is_err());
    }

    #[test]
    fn refuses_absolute_and_rooted_paths() {
        assert!(safe_rel("C:\\Windows\\System32").is_err());
        assert!(safe_rel("\\\\server\\share").is_err());
        assert!(safe_rel("/etc/passwd").is_err());
    }

    #[test]
    fn accepts_ordinary_relative_paths() {
        assert_eq!(safe_rel("dataset.csv").unwrap(), PathBuf::from("dataset.csv"));
        assert_eq!(safe_rel("./a/b.txt").unwrap(), PathBuf::from("a/b.txt"));
    }

    #[test]
    fn rejects_bad_run_ids() {
        assert!(valid_run_id("../x").is_err());
        assert!(valid_run_id("a/b").is_err());
        assert!(valid_run_id("").is_err());
        assert!(valid_run_id("p0b-experiment").is_ok());
    }

    #[test]
    fn parses_quoted_csv() {
        assert_eq!(split_csv_line("a,b,c"), vec!["a", "b", "c"]);
        assert_eq!(split_csv_line("\"a,1\",b"), vec!["a,1", "b"]);
        assert_eq!(split_csv_line("\"say \"\"hi\"\"\",b"), vec!["say \"hi\"", "b"]);
    }
}
