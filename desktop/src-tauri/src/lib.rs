//! ResearchForge Desktop shell.
//!
//! The frontend can only reach data through the commands registered at the
//! bottom of this file. There is deliberately **no** command that accepts a
//! shell string: the only process the backend will ever stop is one whose PID
//! it recorded itself, from a run the supervisor registered. In replay mode
//! (P0-C) no agent process exists at all, and `request_stop` says so instead of
//! pretending to stop something.

mod store;
mod workspace;

use std::path::PathBuf;
use std::sync::Mutex;

use serde_json::{json, Value};
use tauri::Manager;

use store::Store;
use workspace::RunInfo;

#[derive(Clone, Debug)]
pub struct LiveTask {
    pub run_id: String,
    pub pid: u32,
}

pub struct AppState {
    pub store: Store,
    pub root: Mutex<PathBuf>,
    /// Only the supervisor can add entries here; the frontend can only ask for a
    /// stop by run id.
    pub live: Mutex<Vec<LiveTask>>,
}

type R<T> = Result<T, String>;

fn root_of(state: &tauri::State<'_, AppState>) -> R<PathBuf> {
    state
        .root
        .lock()
        .map(|guard| guard.clone())
        .map_err(|_| "workspace root lock poisoned".to_string())
}

// ------------------------------------------------------------------ commands

#[tauri::command]
fn bootstrap(state: tauri::State<'_, AppState>) -> R<Value> {
    let root = root_of(&state)?;
    let runs = workspace::list_runs(&root).unwrap_or_default();
    Ok(json!({
        "app": {
            "name": "ResearchForge Desktop",
            "version": env!("CARGO_PKG_VERSION"),
            "mode": "replay",
            "modeLabel": "历史事件回放",
            "liveRuntime": false,
            "shell": "tauri2",
        },
        "root": workspace::display_path(&root),
        "store": state.store.describe(),
        "history": state.store.history(),
        "runs": runs,
        "contract": { "schema": "rf.task.event.v1", "runtime": "openhands" },
    }))
}

#[tauri::command]
fn list_runs(state: tauri::State<'_, AppState>) -> R<Vec<RunInfo>> {
    let root = root_of(&state)?;
    workspace::list_runs(&root)
}

#[tauri::command]
fn read_events(state: tauri::State<'_, AppState>, run_id: String) -> R<Value> {
    let root = root_of(&state)?;
    let dir = workspace::run_dir(&root, &run_id)?;
    let log = dir.join("execution.log");
    let (events, unparseable) = workspace::parse_log(&log)?;
    state
        .store
        .audit("read_events", &json!({"runId": run_id, "records": events.len()}));
    Ok(json!({
        "runId": run_id,
        "records": events.len(),
        "unparseable": unparseable,
        "events": events,
    }))
}

#[tauri::command]
fn list_files(state: tauri::State<'_, AppState>, run_id: String) -> R<Value> {
    let root = root_of(&state)?;
    let dir = workspace::run_dir(&root, &run_id)?;
    let files = workspace::list_files(&dir, &root)?;
    Ok(json!({"runId": run_id, "files": files}))
}

#[tauri::command]
fn preview_file(state: tauri::State<'_, AppState>, run_id: String, path: String) -> R<Value> {
    let root = root_of(&state)?;
    match workspace::preview(&root, &run_id, &path) {
        Ok(value) => {
            let kind = value.get("kind").and_then(Value::as_str).unwrap_or("?");
            state
                .store
                .audit("preview_file", &json!({"runId": run_id, "path": path, "kind": kind}));
            Ok(value)
        }
        Err(err) => {
            state
                .store
                .audit("preview_file_denied", &json!({"runId": run_id, "path": path, "error": err}));
            Err(err)
        }
    }
}

#[tauri::command]
fn record_open(
    state: tauri::State<'_, AppState>,
    run_id: String,
    title: String,
    records: u64,
    task_state: String,
) -> R<Value> {
    let history = state.store.record_open(&run_id, &title, records, &task_state)?;
    state
        .store
        .audit("record_open", &json!({"runId": run_id, "records": records}));
    Ok(history)
}

#[tauri::command]
fn load_history(state: tauri::State<'_, AppState>) -> R<Value> {
    Ok(state.store.history())
}

#[tauri::command]
fn clear_history(state: tauri::State<'_, AppState>) -> R<Value> {
    state.store.clear_history()?;
    state.store.audit("clear_history", &json!({}));
    Ok(state.store.history())
}

#[tauri::command]
fn audit_tail(state: tauri::State<'_, AppState>, limit: Option<usize>) -> R<Value> {
    Ok(json!({ "entries": state.store.audit_tail(limit.unwrap_or(40)) }))
}

#[tauri::command]
fn set_workspace_root(state: tauri::State<'_, AppState>, root: String) -> R<Value> {
    let candidate = PathBuf::from(&root);
    let resolved = workspace::resolve_root(Some(root.clone()), None)
        .map_err(|err| format!("{err} (given: {candidate:?})"))?;
    workspace::list_runs(&resolved)?;
    state.store.set_config_root(&workspace::display_path(&resolved))?;
    if let Ok(mut guard) = state.root.lock() {
        *guard = resolved.clone();
    }
    state.store.audit("set_workspace_root", &json!({"root": workspace::display_path(&resolved)}));
    Ok(json!({"root": workspace::display_path(&resolved)}))
}

/// Ask the supervisor to stop a live run.
///
/// Nothing is launched in replay mode, so this returns a refusal that the UI
/// renders verbatim. It never runs a shell string: the PID comes from the
/// backend's own registry.
#[tauri::command]
fn request_stop(state: tauri::State<'_, AppState>, run_id: String) -> R<Value> {
    let found = state
        .live
        .lock()
        .map(|tasks| tasks.iter().find(|t| t.run_id == run_id).cloned())
        .unwrap_or(None);

    let Some(task) = found else {
        state.store.audit("request_stop_refused", &json!({"runId": run_id, "reason": "no_live_task"}));
        return Ok(json!({
            "stopped": false,
            "reason": "no_live_task",
            "detail": "当前为历史事件回放模式：桌面端没有启动任何 Agent 进程，因此没有可停止的任务。",
        }));
    };

    #[cfg(windows)]
    let result = std::process::Command::new("taskkill")
        .args(["/PID", &task.pid.to_string(), "/T", "/F"])
        .output();

    #[cfg(not(windows))]
    let result = std::process::Command::new("kill")
        .args(["-TERM", &task.pid.to_string()])
        .output();

    match result {
        Ok(output) => {
            if let Ok(mut tasks) = state.live.lock() {
                tasks.retain(|t| t.run_id != run_id);
            }
            state.store.audit(
                "request_stop",
                &json!({"runId": run_id, "pid": task.pid, "code": output.status.code()}),
            );
            Ok(json!({
                "stopped": output.status.success(),
                "reason": "signal_sent",
                "pid": task.pid,
                "code": output.status.code(),
                "stdout": String::from_utf8_lossy(&output.stdout).trim(),
                "stderr": String::from_utf8_lossy(&output.stderr).trim(),
            }))
        }
        Err(err) => {
            state
                .store
                .audit("request_stop_error", &json!({"runId": run_id, "error": err.to_string()}));
            Ok(json!({"stopped": false, "reason": "signal_failed", "detail": err.to_string()}))
        }
    }
}

// --------------------------------------------------------------------- entry

pub fn build_state(preferred_store_dir: PathBuf, configured_root: Option<String>) -> R<AppState> {
    let fallback = std::env::temp_dir().join("researchforge-desktop");
    let store = Store::open(preferred_store_dir, fallback);
    let root = workspace::resolve_root(None, configured_root.or_else(|| store.config_root()))?;
    Ok(AppState {
        store,
        root: Mutex::new(root),
        live: Mutex::new(Vec::new()),
    })
}

/// Headless data-layer check used by `--selftest` and by the build report.
pub fn selftest(configured_root: Option<String>) -> R<Value> {
    let root = workspace::resolve_root(None, configured_root)?;
    let runs = workspace::list_runs(&root)?;
    let mut detailed = Vec::new();
    for run in &runs {
        let (events, unparseable) = workspace::parse_log(&root.join(&run.id).join("execution.log"))?;
        let files = workspace::list_files(&root.join(&run.id), &root)?;
        let mut previews = Vec::new();
        for file in files.iter().take(8) {
            let Some(path) = file.get("path").and_then(Value::as_str) else { continue };
            if file.get("isDir").and_then(Value::as_bool).unwrap_or(false) {
                continue;
            }
            match workspace::preview(&root, &run.id, path) {
                Ok(value) => previews.push(json!({
                    "path": path,
                    "kind": value.get("kind"),
                    "bytes": value.get("bytes"),
                    "columns": value.get("columns"),
                    "rows": value.get("rows").and_then(Value::as_array).map(|r| r.len()),
                })),
                Err(err) => previews.push(json!({"path": path, "error": err})),
            }
        }
        detailed.push(json!({
            "run": run,
            "events": events.len(),
            "unparseable": unparseable,
            "files": files.len(),
            "previews": previews,
        }));
    }
    Ok(json!({"root": workspace::display_path(&root), "runs": detailed}))
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            // `RF_STATE_DIR` lets a portable/test install keep history next to
            // the project instead of the roaming profile; the normal product
            // path stays `%APPDATA%\<identifier>`.
            let store_dir = match std::env::var("RF_STATE_DIR") {
                Ok(dir) if !dir.trim().is_empty() => PathBuf::from(dir),
                _ => app
                    .path()
                    .app_data_dir()
                    .unwrap_or_else(|_| std::env::temp_dir().join("researchforge-desktop")),
            };
            // The store is resolved before the window loads so the frontend's
            // first `bootstrap` call can answer synchronously with real data.
            let fallback = std::env::temp_dir().join("researchforge-desktop");
            let store = Store::open(store_dir, fallback);
            let configured = store.config_root();
            let root = workspace::resolve_root(None, configured)
                .unwrap_or_else(|_| std::env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));
            app.manage(AppState {
                store,
                root: Mutex::new(root),
                live: Mutex::new(Vec::new()),
            });

            // The window is built here (not from tauri.conf.json) so the WebView2
            // data directory can be redirected with `RF_WEBVIEW_DATA_DIR`. On a
            // normal install the default `%LOCALAPPDATA%\<identifier>` is used.
            let data_dir = std::env::var("RF_WEBVIEW_DATA_DIR")
                .ok()
                .map(|dir| dir.trim().to_string())
                .filter(|dir| !dir.is_empty());
            let mut window = tauri::WebviewWindowBuilder::new(
                app,
                "main",
                tauri::WebviewUrl::App("index.html".into()),
            )
            .title("ResearchForge · 科研工作台")
            .inner_size(1500.0, 940.0)
            .min_inner_size(1180.0, 720.0)
            .center()
            .resizable(true)
            .theme(Some(tauri::Theme::Dark));
            if let Some(dir) = data_dir {
                window = window.data_directory(PathBuf::from(dir));
            }
            window.build()?;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            bootstrap,
            list_runs,
            read_events,
            list_files,
            preview_file,
            record_open,
            load_history,
            clear_history,
            audit_tail,
            set_workspace_root,
            request_stop
        ])
        .run(tauri::generate_context!())
        .expect("error while running ResearchForge Desktop");
}
