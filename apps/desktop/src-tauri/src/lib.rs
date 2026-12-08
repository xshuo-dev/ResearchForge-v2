//! ResearchForge Desktop shell.
//!
//! The frontend can only reach data through the commands registered at the
//! bottom of this file. There is deliberately **no** command that accepts a
//! shell string: the only process the backend will ever stop is one whose PID
//! it recorded itself, from a run the supervisor registered. In replay mode
//! (P0-C) no agent process exists at all, and `request_stop` says so instead of
//! pretending to stop something.

mod runtime;
mod sidecar;
mod store;
mod workspace;

use std::path::PathBuf;
use std::sync::Mutex;

use serde::Deserialize;
use serde_json::{json, Value};
use tauri::Manager;

use store::Store;
use workspace::RunInfo;

#[derive(Clone, Debug)]
pub struct LiveTask {
    pub run_id: String,
    pub pid: u32,
}

/// Provider configuration submitted by the Model Center UI. Field names are
/// camelCase on the JS side; serde maps them back to snake_case here. The API
/// key is a transient request value and is never stored in plaintext by this
/// command — the sidecar encrypts it before persistence.
#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ProviderConfigRequest {
    pub provider: String,
    pub base_url: String,
    pub model: String,
    pub key_env: String,
    pub api_key: String,
}
pub struct AppState {
    pub store: Store,
    pub root: Mutex<PathBuf>,
    /// Only the supervisor can add entries here; the frontend can only ask for a
    /// stop by run id.
    pub live: Mutex<Vec<LiveTask>>,
    /// Python sidecar (loopback HTTP + per-launch token). `None` means the shell
    /// fell back to its in-process reader, which is what `--selftest` uses.
    pub sidecar: Mutex<Option<sidecar::Sidecar>>,
    /// Why the sidecar is not running, surfaced in `bootstrap` so a degraded
    /// state is visible in the UI instead of silently changing behaviour.
    pub sidecar_error: Mutex<Option<String>>,
    /// The interpreter the shell resolved (or why it could not). Diagnostics
    /// read this instead of guessing from the process environment.
    pub runtime: Mutex<Option<runtime::PythonRuntime>>,
}

type R<T> = Result<T, String>;

/// Read a small JSON document without failing the caller: a missing or corrupt
/// file (first launch, torn write) simply means "no saved value".
trait ReadJson {
    fn pipe_read_json(&self) -> Value;
}

impl ReadJson for std::path::Path {
    fn pipe_read_json(&self) -> Value {
        std::fs::read_to_string(self)
            .ok()
            .and_then(|text| serde_json::from_str::<Value>(&text).ok())
            .unwrap_or(Value::Null)
    }
}

fn root_of(state: &tauri::State<'_, AppState>) -> R<PathBuf> {
    state
        .root
        .lock()
        .map(|guard| guard.clone())
        .map_err(|_| "workspace root lock poisoned".to_string())
}

/// Route a read/write through the Python sidecar when it is running.
/// `None` means "no sidecar": the caller then uses the in-process Rust path.
fn via_sidecar(
    state: &tauri::State<'_, AppState>,
    method: &str,
    path: &str,
    body: Option<Value>,
) -> Option<R<Value>> {
    let guard = state.sidecar.lock().ok()?;
    let worker = guard.as_ref()?;
    Some(worker.request(method, path, body.as_ref()))
}

fn shutdown_sidecar(state: &AppState) -> Vec<u32> {
    match state.sidecar.lock() {
        Ok(mut guard) => match guard.take() {
            Some(mut worker) => {
                let killed = worker.shutdown();
                state.store.audit("sidecar_stop", &json!({"pids": killed}));
                killed
            }
            None => Vec::new(),
        },
        Err(_) => Vec::new(),
    }
}

// ------------------------------------------------------------------ commands


// ---------------------------------------------------------------- P1 harness
fn urlencode(value: &str) -> String {
    let mut out = String::with_capacity(value.len());
    for byte in value.as_bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => out.push(*byte as char),
            _ => out.push_str(&format!("%{byte:02X}")),
        }
    }
    out
}

fn sidecar_parts(state: &tauri::State<'_, AppState>) -> R<(u16, String)> {
    let guard = state.sidecar.lock().map_err(|_| "sidecar lock poisoned".to_string())?;
    match guard.as_ref() {
        Some(worker) => Ok((worker.port, worker.token())),
        None => Err("local sidecar is not running".to_string()),
    }
}

#[tauri::command]
fn list_approvals(state: tauri::State<'_, AppState>, status: Option<String>) -> R<Value> {
    let path = match status {
        Some(value) => format!("/v1/approvals?status={value}"),
        None => "/v1/approvals".to_string(),
    };
    via_sidecar(&state, "GET", &path, None).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn mcp_status(state: tauri::State<'_, AppState>) -> R<Value> {
    via_sidecar(&state, "GET", "/v1/mcp", None).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Generic, allow-listed bridge for the RC17–RC20 research endpoints.
///
/// Only paths under `/v1/` are accepted; the sidecar still enforces its own
/// per-launch token and route validation. This exists so newly added research
/// routes do not each need a bespoke Rust command.
#[tauri::command]
fn sidecar_request(
    state: tauri::State<'_, AppState>,
    method: String,
    path: String,
    body: Option<Value>,
) -> R<Value> {
    if !path.starts_with("/v1/") {
        return Err("only /v1 sidecar paths are allowed".into());
    }
    let verb = method.to_uppercase();
    if !matches!(verb.as_str(), "GET" | "POST" | "PUT" | "DELETE") {
        return Err(format!("unsupported method: {verb}"));
    }
    via_sidecar(&state, &verb, &path, body)
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn decide_approval(
    state: tauri::State<'_, AppState>,
    approval_id: String,
    decision: String,
    note: Option<String>,
) -> R<Value> {
    let result = via_sidecar(
        &state,
        "POST",
        &format!("/v1/approvals/{approval_id}"),
        Some(json!({ "decision": decision, "note": note.unwrap_or_default() })),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()));
    state
        .store
        .audit("approval_decided", &json!({ "approvalId": approval_id, "decision": decision }));
    result
}

#[tauri::command]
fn load_agent_profile(state: tauri::State<'_, AppState>) -> R<Value> {
    via_sidecar(&state, "GET", "/v1/agent/profile", None)
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn save_agent_profile(state: tauri::State<'_, AppState>, profile: Value) -> R<Value> {
    let result = via_sidecar(&state, "PUT", "/v1/agent/profile", Some(profile.clone()))
        .unwrap_or_else(|| Err("local sidecar is not running".into()));
    state.store.audit("agent_profile_saved", &profile);
    result
}

#[tauri::command]
fn list_project_files(state: tauri::State<'_, AppState>, project_id: String) -> R<Value> {
    via_sidecar(&state, "GET", &format!("/v1/projects/{project_id}/files"), None)
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn read_project_file(state: tauri::State<'_, AppState>, project_id: String, rel: String) -> R<Value> {
    let encoded = urlencode(&rel);
    via_sidecar(
        &state,
        "GET",
        &format!("/v1/projects/{project_id}/file?rel={encoded}"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn write_project_file(state: tauri::State<'_, AppState>, project_id: String, rel: String, text: String) -> R<Value> {
    via_sidecar(
        &state,
        "POST",
        &format!("/v1/projects/{project_id}/file"),
        Some(json!({ "rel": rel, "text": text })),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn rename_project_file(state: tauri::State<'_, AppState>, project_id: String, rel: String, to: String) -> R<Value> {
    via_sidecar(
        &state,
        "PUT",
        &format!("/v1/projects/{project_id}/file"),
        Some(json!({ "rel": rel, "to": to })),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn delete_project_file(state: tauri::State<'_, AppState>, project_id: String, rel: String) -> R<Value> {
    let encoded = urlencode(&rel);
    via_sidecar(
        &state,
        "DELETE",
        &format!("/v1/projects/{project_id}/file?rel={encoded}"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn host_info(state: tauri::State<'_, AppState>) -> R<Value> {
    via_sidecar(&state, "GET", "/v1/host", None).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn list_projects(state: tauri::State<'_, AppState>) -> R<Value> {
    via_sidecar(&state, "GET", "/v1/projects", None).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn create_project(
    state: tauri::State<'_, AppState>,
    name: String,
    root: Option<String>,
    attach_existing: Option<bool>,
) -> R<Value> {
    let mut body = json!({ "name": name });
    if attach_existing.unwrap_or(false) {
        body["attachExisting"] = json!(true);
        body["root"] = json!(root.unwrap_or_default());
    }
    via_sidecar(&state, "POST", "/v1/projects", Some(body))
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn search_projects(state: tauri::State<'_, AppState>, query: String, include_archived: bool) -> R<Value> {
    let mut path = "/v1/projects?".to_string();
    if !query.is_empty() {
        path.push_str(&format!("q={}&", urlencode(&query)));
    }
    if include_archived {
        path.push_str("includeArchived=1");
    }
    via_sidecar(&state, "GET", &path, None).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn update_project(state: tauri::State<'_, AppState>, project_id: String, request: Value) -> R<Value> {
    via_sidecar(
        &state,
        "PATCH",
        &format!("/v1/projects/{project_id}"),
        Some(request),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn clone_project(state: tauri::State<'_, AppState>, project_id: String, name: String) -> R<Value> {
    via_sidecar(
        &state,
        "POST",
        "/v1/projects/clone",
        Some(json!({ "projectId": project_id, "name": name })),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn project_context(state: tauri::State<'_, AppState>, project_id: String) -> R<Value> {
    via_sidecar(
        &state,
        "GET",
        &format!("/v1/projects/{project_id}/context"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn list_project_memory(state: tauri::State<'_, AppState>, project_id: String, kind: Option<String>) -> R<Value> {
    let suffix = kind.map(|k| format!("?kind={}", urlencode(&k))).unwrap_or_default();
    via_sidecar(
        &state,
        "GET",
        &format!("/v1/projects/{project_id}/memory{suffix}"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn add_project_memory(state: tauri::State<'_, AppState>, project_id: String, request: Value) -> R<Value> {
    via_sidecar(
        &state,
        "POST",
        &format!("/v1/projects/{project_id}/memory"),
        Some(request),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn list_project_risks(state: tauri::State<'_, AppState>, project_id: String, status: Option<String>) -> R<Value> {
    let suffix = status.map(|s| format!("?status={}", urlencode(&s))).unwrap_or_default();
    via_sidecar(
        &state,
        "GET",
        &format!("/v1/projects/{project_id}/risks{suffix}"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn add_project_risk(state: tauri::State<'_, AppState>, project_id: String, request: Value) -> R<Value> {
    via_sidecar(
        &state,
        "POST",
        &format!("/v1/projects/{project_id}/risks"),
        Some(request),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn set_project_risk_status(state: tauri::State<'_, AppState>, project_id: String, risk_id: String, status: String) -> R<Value> {
    via_sidecar(
        &state,
        "PUT",
        &format!("/v1/projects/{project_id}/risks/{risk_id}/status"),
        Some(json!({ "status": status })),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn project_budget(state: tauri::State<'_, AppState>, project_id: String) -> R<Value> {
    via_sidecar(
        &state,
        "GET",
        &format!("/v1/projects/{project_id}/budget"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn search_literature(state: tauri::State<'_, AppState>, project_id: String, request: Value) -> R<Value> {
    via_sidecar(
        &state,
        "POST",
        &format!("/v1/projects/{project_id}/literature/search"),
        Some(request),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn list_literature_works(state: tauri::State<'_, AppState>, project_id: String) -> R<Value> {
    via_sidecar(
        &state,
        "GET",
        &format!("/v1/projects/{project_id}/knowledge-base"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn fetch_literature_by_doi(state: tauri::State<'_, AppState>, project_id: String, request: Value) -> R<Value> {
    via_sidecar(
        &state,
        "POST",
        &format!("/v1/projects/{project_id}/literature/doi"),
        Some(request),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn list_literature_search_history(state: tauri::State<'_, AppState>, project_id: String, limit: Option<u32>) -> R<Value> {
    let query = limit.map(|l| format!("?limit={l}")).unwrap_or_default();
    via_sidecar(
        &state,
        "GET",
        &format!("/v1/projects/{project_id}/literature/search-history{query}"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn list_literature_notes(state: tauri::State<'_, AppState>, project_id: String, item_id: String) -> R<Value> {
    via_sidecar(
        &state,
        "GET",
        &format!("/v1/projects/{project_id}/collect/{item_id}/notes"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn add_literature_note(state: tauri::State<'_, AppState>, project_id: String, item_id: String, request: Value) -> R<Value> {
    via_sidecar(
        &state,
        "POST",
        &format!("/v1/projects/{project_id}/collect/{item_id}/notes"),
        Some(request),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn update_literature_note(state: tauri::State<'_, AppState>, project_id: String, item_id: String, note_id: String, request: Value) -> R<Value> {
    via_sidecar(
        &state,
        "PUT",
        &format!("/v1/projects/{project_id}/collect/{item_id}/notes/{note_id}"),
        Some(request),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn remove_literature_note(state: tauri::State<'_, AppState>, project_id: String, item_id: String, note_id: String) -> R<Value> {
    via_sidecar(
        &state,
        "DELETE",
        &format!("/v1/projects/{project_id}/collect/{item_id}/notes/{note_id}"),
        None,
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn read_literature(state: tauri::State<'_, AppState>, project_id: String, item_id: String, request: Value) -> R<Value> {
    via_sidecar(
        &state,
        "POST",
        &format!("/v1/projects/{project_id}/literature/{item_id}/read"),
        Some(request),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn upload_literature_document(state: tauri::State<'_, AppState>, project_id: String, request: Value) -> R<Value> {
    via_sidecar(
        &state,
        "POST",
        &format!("/v1/projects/{project_id}/literature/upload"),
        Some(request),
    )
    .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn list_tasks(state: tauri::State<'_, AppState>, project_id: Option<String>) -> R<Value> {
    let path = match project_id {
        Some(id) => format!("/v1/tasks?project={id}"),
        None => "/v1/tasks".to_string(),
    };
    via_sidecar(&state, "GET", &path, None).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn get_task(state: tauri::State<'_, AppState>, task_id: String) -> R<Value> {
    let path = format!("/v1/tasks/{task_id}");
    via_sidecar(&state, "GET", &path, None).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn start_run(
    state: tauri::State<'_, AppState>,
    project_id: String,
    title: String,
    argv: Vec<String>,
    approval_mode: Option<String>,
    timeout_seconds: Option<f64>,
) -> R<Value> {
    let body = json!({
        "projectId": project_id,
        "title": title,
        "argv": argv,
        "approvalMode": approval_mode.unwrap_or_else(|| "auto".to_string()),
        "timeoutSeconds": timeout_seconds.unwrap_or(120.0),
    });
    state
        .store
        .audit("start_run", &json!({"project": project_id, "argv": body["argv"]}));
    via_sidecar(&state, "POST", "/v1/runs", Some(body))
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

fn run_action(state: &tauri::State<'_, AppState>, run_id: &str, action: &str, body: Option<Value>) -> R<Value> {
    let path = format!("/v1/runs/{run_id}/{action}");
    state.store.audit(&format!("run_{action}"), &json!({"run": run_id}));
    via_sidecar(state, "POST", &path, body).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

fn store_audit(state: &tauri::State<'_, AppState>, action: &str, detail: Value) {
    let _ = state.store.audit(action, &detail);
}

fn missing_sidecar(state: &tauri::State<'_, AppState>) -> String {
    state
        .sidecar_error
        .lock()
        .ok()
        .and_then(|guard| guard.clone())
        .unwrap_or_else(|| "local sidecar is not running".to_string())
}

#[tauri::command]
fn list_market(state: tauri::State<'_, AppState>) -> R<Value> {
    match via_sidecar(&state, "GET", "/v1/market", None) {
        Some(result) => result,
        None => Err(missing_sidecar(&state)),
    }
}

#[tauri::command]
fn install_market(state: tauri::State<'_, AppState>, id: String, force: Option<bool>) -> R<Value> {
    let body = json!({ "id": id, "force": force.unwrap_or(false) });
    let result = match via_sidecar(&state, "POST", "/v1/market/install", Some(body)) {
        Some(inner) => inner,
        None => Err(missing_sidecar(&state)),
    };
    store_audit(&state, "market_install", json!({ "id": id }));
    result
}

#[tauri::command]
fn remove_market(state: tauri::State<'_, AppState>, id: String) -> R<Value> {
    let path = format!("/v1/market/{}", urlencode(&id));
    let result = match via_sidecar(&state, "DELETE", &path, None) {
        Some(inner) => inner,
        None => Err(missing_sidecar(&state)),
    };
    store_audit(&state, "market_remove", json!({ "id": id }));
    result
}

#[tauri::command]
fn set_extension_state(state: tauri::State<'_, AppState>, id: String, state_name: String) -> R<Value> {
    let path = format!("/v1/extensions/{}/state", urlencode(&id));
    let body = json!({ "state": state_name });
    let result = match via_sidecar(&state, "POST", &path, Some(body)) {
        Some(inner) => inner,
        None => Err(missing_sidecar(&state)),
    };
    store_audit(&state, "extension_state", json!({ "id": id, "state": state_name }));
    result
}

#[tauri::command]
fn list_skills(state: tauri::State<'_, AppState>) -> R<Value> {
    match via_sidecar(&state, "GET", "/v1/skills", None) {
        Some(result) => result,
        None => Err(missing_sidecar(&state)),
    }
}

// --- thesis studio (P3) -------------------------------------------------------------------

fn thesis_call(
    state: &tauri::State<'_, AppState>,
    method: &str,
    path: &str,
    body: Option<Value>,
    audit: &str,
    detail: Value,
) -> R<Value> {
    let result = match via_sidecar(state, method, path, body) {
        Some(inner) => inner,
        None => Err(missing_sidecar(state)),
    };
    store_audit(state, audit, detail);
    result
}


/// One audited research call: the front end never talks to the sidecar by itself.
fn research_call(state: &tauri::State<'_, AppState>, method: &str, path: &str, body: Option<Value>, audit: &str, detail: Value) -> R<Value> {
    let result = match via_sidecar(state, method, path, body) {
        Some(value) => value,
        None => return Err(missing_sidecar(state)),
    };
    store_audit(state, audit, detail);
    result
}


#[tauri::command]
fn list_research_runs(state: tauri::State<'_, AppState>) -> R<Value> {
    let value = research_call(&state, "GET", "/v1/research/runs", None, "research_list", json!({}))?;
    Ok(json!({ "runs": value.get("runs").cloned().unwrap_or_else(|| json!([])) }))
}

#[tauri::command]
fn start_research_run(state: tauri::State<'_, AppState>, request: Value) -> R<Value> {
    let value = research_call(&state, "POST", "/v1/research/runs", Some(request.clone()), "research_start", request)?;
    Ok(value.get("run").cloned().unwrap_or(Value::Null))
}

#[tauri::command]
fn load_research_run(state: tauri::State<'_, AppState>, run_id: String) -> R<Value> {
    let path = format!("/v1/research/runs/{run_id}");
    let value = research_call(&state, "GET", &path, None, "research_load", json!({ "runId": run_id }))?;
    Ok(value.get("run").cloned().unwrap_or(Value::Null))
}

#[tauri::command]
fn resume_research_run(state: tauri::State<'_, AppState>, run_id: String, decision: String) -> R<Value> {
    let path = format!("/v1/research/runs/{run_id}/resume");
    let value = research_call(&state, "POST", &path, Some(json!({ "decision": decision })), "research_resume", json!({ "runId": run_id, "decision": decision }))?;
    Ok(value.get("run").cloned().unwrap_or(Value::Null))
}

#[tauri::command]
fn cancel_research_run(state: tauri::State<'_, AppState>, run_id: String) -> R<Value> {
    let path = format!("/v1/research/runs/{run_id}/cancel");
    let value = research_call(&state, "POST", &path, Some(json!({})), "research_cancel", json!({ "runId": run_id }))?;
    Ok(value.get("run").cloned().unwrap_or(Value::Null))
}

#[tauri::command]
fn list_research_commands(state: tauri::State<'_, AppState>) -> R<Value> {
    let value = research_call(&state, "GET", "/v1/research/commands", None, "research_commands", json!({}))?;
    Ok(json!({ "commands": value.get("commands").cloned().unwrap_or_else(|| json!([])) }))
}

#[tauri::command]
fn run_research_command(state: tauri::State<'_, AppState>, request: Value) -> R<Value> {
    let value = research_call(&state, "POST", "/v1/research/commands", Some(request.clone()), "research_command", request)?;
    Ok(value.get("command").cloned().unwrap_or(Value::Null))
}

#[tauri::command]
fn cancel_research_command(state: tauri::State<'_, AppState>, run_id: String) -> R<Value> {
    let path = format!("/v1/research/commands/{run_id}/cancel");
    let value = research_call(&state, "POST", &path, Some(json!({})), "research_command_cancel", json!({ "runId": run_id }))?;
    Ok(value.get("command").cloned().unwrap_or(Value::Null))
}

#[tauri::command]
fn list_capabilities(state: tauri::State<'_, AppState>) -> R<Value> {
    research_call(&state, "GET", "/v1/research/capabilities", None, "capabilities_list", json!({}))
}

#[tauri::command]
fn execute_capability(state: tauri::State<'_, AppState>, capability_id: String, request: Value) -> R<Value> {
    let path = format!("/v1/research/capabilities/{capability_id}/execute");
    let value = research_call(
        &state,
        "POST",
        &path,
        Some(request.clone()),
        "capability_execute",
        json!({ "capabilityId": capability_id }),
    )?;
    Ok(json!({ "capabilityId": capability_id, "result": value.get("result").cloned().unwrap_or_else(|| value.clone()) }))
}

#[tauri::command]
fn thesis_create(
    state: tauri::State<'_, AppState>,
    project_id: String,
    title: String,
    degree: String,
    discipline: String,
) -> R<Value> {
    let body = json!({
        "projectId": project_id,
        "title": title,
        "degree": degree,
        "discipline": discipline,
    });
    thesis_call(&state, "POST", "/v1/thesis", Some(body), "thesis_create", json!({"projectId": project_id}))
}

#[tauri::command]
fn thesis_load(state: tauri::State<'_, AppState>, project_id: String) -> R<Value> {
    let path = format!("/v1/thesis/{}", urlencode(&project_id));
    thesis_call(&state, "GET", &path, None, "thesis_load", json!({"projectId": project_id}))
}

#[tauri::command]
fn thesis_save_chapter(
    state: tauri::State<'_, AppState>,
    project_id: String,
    chapter_id: String,
    body: String,
) -> R<Value> {
    let path = format!("/v1/thesis/{}/chapter", urlencode(&project_id));
    let payload = json!({ "chapterId": chapter_id, "body": body });
    thesis_call(
        &state,
        "PUT",
        &path,
        Some(payload),
        "thesis_save_chapter",
        json!({"projectId": project_id, "chapterId": chapter_id}),
    )
}

#[tauri::command]
fn thesis_set_template(state: tauri::State<'_, AppState>, project_id: String, path: String) -> R<Value> {
    let route = format!("/v1/thesis/{}/template", urlencode(&project_id));
    let payload = json!({ "path": path });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_set_template",
        json!({"projectId": project_id}),
    )
}

#[tauri::command]
fn thesis_export(state: tauri::State<'_, AppState>, project_id: String, stem: String) -> R<Value> {
    let route = format!("/v1/thesis/{}/export", urlencode(&project_id));
    let payload = json!({ "stem": stem });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_export",
        json!({"projectId": project_id, "stem": stem}),
    )
}

#[tauri::command]
fn rc22_call(
    state: tauri::State<'_, AppState>,
    operation: String,
    project_id: String,
    action: String,
    payload: Option<Value>,
) -> R<Value> {
    let method = if action == "export" || action == "status" { "GET" } else { "POST" };
    let path = format!("/v1/projects/{}/{}/{}", urlencode(&project_id), operation, action);
    let detail = json!({ "projectId": project_id, "operation": operation, "action": action });
    thesis_call(&state, method, &path, payload, "rc22_call", detail)
}

#[tauri::command]
fn thesis_search(
    state: tauri::State<'_, AppState>,
    project_id: String,
    query: String,
    provider: String,
) -> R<Value> {
    let route = format!("/v1/thesis/{}/search", urlencode(&project_id));
    let payload = json!({ "query": query, "provider": provider });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_search",
        json!({"projectId": project_id, "provider": provider}),
    )
}

#[tauri::command]
fn thesis_verify(
    state: tauri::State<'_, AppState>,
    project_id: String,
    works: Value,
    provider: String,
) -> R<Value> {
    let route = format!("/v1/thesis/{}/verify", urlencode(&project_id));
    let payload = json!({ "works": works, "provider": provider });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_verify",
        json!({"projectId": project_id}),
    )
}

#[tauri::command]
fn thesis_import_records(
    state: tauri::State<'_, AppState>,
    project_id: String,
    text: String,
    format: String,
) -> R<Value> {
    let route = format!("/v1/thesis/{}/records", urlencode(&project_id));
    let payload = json!({ "text": text, "format": format });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_import_records",
        json!({"projectId": project_id, "format": format}),
    )
}

#[tauri::command]
fn thesis_export_records(state: tauri::State<'_, AppState>, project_id: String, format: String) -> R<Value> {
    let route = format!("/v1/thesis/{}/records?format={}", urlencode(&project_id), urlencode(&format));
    thesis_call(
        &state,
        "GET",
        &route,
        None,
        "thesis_export_records",
        json!({"projectId": project_id, "format": format}),
    )
}

#[tauri::command]
fn thesis_claims(state: tauri::State<'_, AppState>, project_id: String) -> R<Value> {
    let route = format!("/v1/thesis/{}/claims", urlencode(&project_id));
    thesis_call(&state, "GET", &route, None, "thesis_claims", json!({"projectId": project_id}))
}

#[tauri::command]
fn thesis_add_claim(
    state: tauri::State<'_, AppState>,
    project_id: String,
    text: String,
    sources: Value,
    simulated: bool,
    experiment: String,
    notes: String,
) -> R<Value> {
    let route = format!("/v1/thesis/{}/claims", urlencode(&project_id));
    let payload = json!({
        "text": text,
        "sources": sources,
        "simulated": simulated,
        "experiment": experiment,
        "notes": notes,
    });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_add_claim",
        json!({"projectId": project_id}),
    )
}

#[tauri::command]
fn thesis_comments(state: tauri::State<'_, AppState>, project_id: String) -> R<Value> {
    let route = format!("/v1/thesis/{}/comments", urlencode(&project_id));
    thesis_call(&state, "GET", &route, None, "thesis_comments", json!({"projectId": project_id}))
}

#[tauri::command]
fn thesis_add_comment(
    state: tauri::State<'_, AppState>,
    project_id: String,
    chapter: String,
    anchor: String,
    body: String,
    author: String,
) -> R<Value> {
    let route = format!("/v1/thesis/{}/comments", urlencode(&project_id));
    let payload = json!({
        "chapter": chapter,
        "anchor": anchor,
        "body": body,
        "author": author,
    });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_add_comment",
        json!({"projectId": project_id, "chapter": chapter}),
    )
}

#[tauri::command]
fn thesis_resolve_comment(
    state: tauri::State<'_, AppState>,
    project_id: String,
    comment_id: String,
    state_name: String,
) -> R<Value> {
    let route = format!(
        "/v1/thesis/{}/comments/{}/resolve",
        urlencode(&project_id),
        urlencode(&comment_id)
    );
    let payload = json!({ "state": state_name });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_resolve_comment",
        json!({"projectId": project_id, "commentId": comment_id}),
    )
}

#[tauri::command]
fn thesis_diff(
    state: tauri::State<'_, AppState>,
    project_id: String,
    chapter_id: String,
    body: String,
) -> R<Value> {
    let route = format!("/v1/thesis/{}/diff", urlencode(&project_id));
    let payload = json!({ "chapterId": chapter_id, "body": body });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_diff",
        json!({"projectId": project_id, "chapterId": chapter_id}),
    )
}

#[tauri::command]
fn thesis_outline(state: tauri::State<'_, AppState>, project_id: String, requirement: String) -> R<Value> {
    let route = format!("/v1/thesis/{}/outline", urlencode(&project_id));
    let payload = json!({ "requirement": requirement });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_outline",
        json!({"projectId": project_id}),
    )
}

#[tauri::command]
fn thesis_write_chapter(
    state: tauri::State<'_, AppState>,
    project_id: String,
    chapter_id: String,
    requirement: String,
    mode: String,
    instruction: String,
    use_literature: bool,
    save: bool,
) -> R<Value> {
    let route = format!(
        "/v1/thesis/{}/chapters/{}/write",
        urlencode(&project_id),
        urlencode(&chapter_id)
    );
    let payload = json!({
        "requirement": requirement,
        "mode": mode,
        "instruction": instruction,
        "useLiterature": use_literature,
        "save": save,
    });
    thesis_call(
        &state,
        "POST",
        &route,
        Some(payload),
        "thesis_write_chapter",
        json!({"projectId": project_id, "chapterId": chapter_id, "mode": mode}),
    )
}

#[tauri::command]
fn project_pdf(state: tauri::State<'_, AppState>, project_id: String, rel: String) -> R<Value> {
    let route = format!("/v1/projects/{}/pdf?rel={}", urlencode(&project_id), urlencode(&rel));
    thesis_call(&state, "GET", &route, None, "project_pdf", json!({"projectId": project_id, "rel": rel}))
}

#[tauri::command]
fn project_pdf_bytes(state: tauri::State<'_, AppState>, project_id: String, rel: String) -> R<Value> {
    let route = format!(
        "/v1/projects/{}/pdf-bytes?rel={}",
        urlencode(&project_id),
        urlencode(&rel)
    );
    thesis_call(
        &state,
        "GET",
        &route,
        None,
        "project_pdf_bytes",
        json!({"projectId": project_id, "rel": rel}),
    )
}

#[tauri::command]
fn start_agent_run(
    state: tauri::State<'_, AppState>,
    project_id: String,
    title: String,
    prompt: String,
    approval_mode: Option<String>,
    max_iterations: Option<u32>,
    timeout_seconds: Option<f64>,
) -> R<Value> {
    let body = json!({
        "projectId": project_id,
        "title": title,
        "prompt": prompt,
        "approvalMode": approval_mode.unwrap_or_else(|| "auto".to_string()),
        "maxIterations": max_iterations.unwrap_or(8),
        "timeoutSeconds": timeout_seconds.unwrap_or(900.0),
    });
    let prompt_chars = body["prompt"].as_str().map(|text| text.chars().count()).unwrap_or(0);
    state.store.audit(
        "start_agent_run",
        &json!({"project": project_id, "promptChars": prompt_chars}),
    );
    via_sidecar(&state, "POST", "/v1/agent/runs", Some(body))
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

#[tauri::command]
fn agent_run_action(
    state: tauri::State<'_, AppState>,
    run_id: String,
    action: String,
    note: Option<String>,
) -> R<Value> {
    let path = format!("/v1/agent/runs/{run_id}/{action}");
    state
        .store
        .audit(&format!("agent_run_{action}"), &json!({"run": run_id}));
    let body = match action.as_str() {
        "deny" => Some(json!({ "note": note.unwrap_or_else(|| "operator denied".into()) })),
        "cancel" => Some(json!({ "reason": note.unwrap_or_else(|| "operator cancelled".into()) })),
        _ => None,
    };
    via_sidecar(&state, "POST", &path, body).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Conversation-first workspace: list recent conversations.
#[tauri::command]
fn list_conversations(state: tauri::State<'_, AppState>) -> R<Value> {
    via_sidecar(&state, "GET", "/v1/conversations", None)
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Conversation-first workspace: create a new conversation.
#[tauri::command]
fn create_conversation(state: tauri::State<'_, AppState>, title: Option<String>) -> R<Value> {
    let body = json!({ "title": title.unwrap_or_else(|| "\u{65b0}\u{5bf9}\u{8bdd}".to_string()) });
    via_sidecar(&state, "POST", "/v1/conversations", Some(body))
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Conversation-first workspace: fetch a conversation with its messages.
#[tauri::command]
fn get_conversation(state: tauri::State<'_, AppState>, conversation_id: String) -> R<Value> {
    let route = format!("/v1/conversations/{}", urlencode(&conversation_id));
    via_sidecar(&state, "GET", &route, None).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Conversation-first workspace: send a goal and get a real model-generated plan.
#[tauri::command]
fn send_conversation_message(
    state: tauri::State<'_, AppState>,
    conversation_id: String,
    content: String,
) -> R<Value> {
    let route = format!("/v1/conversations/{}/messages", urlencode(&conversation_id));
    let body = json!({ "content": content });
    via_sidecar(&state, "POST", &route, Some(body)).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Conversation-first workspace: confirm a plan and create the real project.
#[tauri::command]
fn confirm_conversation_plan(
    state: tauri::State<'_, AppState>,
    conversation_id: String,
    plan: Option<Value>,
) -> R<Value> {
    let route = format!("/v1/conversations/{}/confirm", urlencode(&conversation_id));
    let body = json!({ "plan": plan });
    via_sidecar(&state, "POST", &route, Some(body)).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Agent Registry: list the specialized research agents.
#[tauri::command]
fn list_agents(state: tauri::State<'_, AppState>) -> R<Value> {
    via_sidecar(&state, "GET", "/v1/agents", None)
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Agent Registry: fetch one agent definition.
#[tauri::command]
fn get_agent(state: tauri::State<'_, AppState>, agent_id: String) -> R<Value> {
    let route = format!("/v1/agents/{}", urlencode(&agent_id));
    via_sidecar(&state, "GET", &route, None).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Agent Registry: start a real agent run through the Agent Runner.
#[tauri::command]
fn run_agent(
    state: tauri::State<'_, AppState>,
    agent_id: String,
    project_id: String,
    prompt: String,
    title: Option<String>,
    approval_mode: Option<String>,
    max_iterations: Option<u32>,
    timeout_seconds: Option<f64>,
) -> R<Value> {
    let route = format!("/v1/agents/{}/run", urlencode(&agent_id));
    let body = json!({
        "projectId": project_id,
        "prompt": prompt,
        "title": title,
        "approvalMode": approval_mode.unwrap_or_else(|| "auto".to_string()),
        "maxIterations": max_iterations.unwrap_or(8),
        "timeoutSeconds": timeout_seconds.unwrap_or(900.0),
    });
    via_sidecar(&state, "POST", &route, Some(body)).unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Multi-model Provider Gateway: masked provider status (never exposes the key).
#[tauri::command]
fn get_provider_status(state: tauri::State<'_, AppState>) -> R<Value> {
    via_sidecar(&state, "GET", "/v1/provider", None)
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Multi-model Provider Gateway: store a DPAPI-protected provider configuration.
#[tauri::command]
fn set_provider_config(
    state: tauri::State<'_, AppState>,
    request: ProviderConfigRequest,
) -> R<Value> {
    let body = json!({
        "provider": request.provider,
        "baseUrl": request.base_url,
        "model": request.model,
        "keyEnv": request.key_env,
        "apiKey": request.api_key,
    });
    via_sidecar(&state, "POST", "/v1/provider", Some(body))
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}

/// Multi-model Provider Gateway: run a real connectivity test through litellm.
#[tauri::command]
fn test_provider_connection(state: tauri::State<'_, AppState>) -> R<Value> {
    via_sidecar(&state, "POST", "/v1/provider/test", Some(json!({})))
        .unwrap_or_else(|| Err("local sidecar is not running".into()))
}
#[tauri::command]
fn approve_run(state: tauri::State<'_, AppState>, run_id: String) -> R<Value> {
    run_action(&state, &run_id, "approve", None)
}

#[tauri::command]
fn deny_run(state: tauri::State<'_, AppState>, run_id: String, note: Option<String>) -> R<Value> {
    run_action(&state, &run_id, "deny", Some(json!({ "note": note.unwrap_or_else(|| "operator denied".into()) })))
}

#[tauri::command]
fn cancel_run(state: tauri::State<'_, AppState>, run_id: String, reason: Option<String>) -> R<Value> {
    run_action(
        &state,
        &run_id,
        "cancel",
        Some(json!({ "reason": reason.unwrap_or_else(|| "operator cancelled".into()) })),
    )
}

/// Forward the sidecar's SSE stream to the webview as `rf-task-event` events.
#[tauri::command]
fn stream_task_events(app: tauri::AppHandle, state: tauri::State<'_, AppState>, task_id: String) -> R<Value> {
    use tauri::Emitter;
    let (port, token) = sidecar_parts(&state)?;
    let path = format!("/v1/stream?task={task_id}&since=0");
    let handle = app.clone();
    std::thread::spawn(move || {
        let mut stream = match sidecar::open_stream(port, &token, &path) {
            Ok(stream) => stream,
            Err(err) => {
                let _ = handle.emit("rf-task-stream-error", json!({"error": err}));
                return;
            }
        };
        let mut finished = false;
        let mut forward = |event: Value| {
            let kind = event.get("type").and_then(Value::as_str).unwrap_or("");
            if matches!(kind, "task.completed" | "task.failed" | "task.cancelled" | "task.cancellation_failed") {
                finished = true;
            }
            let _ = handle.emit("rf-task-event", event);
        };
        if let Err(err) = sidecar::read_frames(&mut stream, &mut forward) {
            let _ = handle.emit("rf-task-stream-error", json!({"error": err}));
        }
        if !finished {
            let _ = handle.emit("rf-task-event", json!({"type": "stream.closed"}));
        }
    });
    Ok(json!({"streaming": true, "port": port, "taskId": task_id}))
}

#[tauri::command]
fn bootstrap(state: tauri::State<'_, AppState>) -> R<Value> {
    let root = root_of(&state)?;
    let sidecar_info = match state.sidecar.lock() {
        Ok(guard) => guard.as_ref().map(|worker| worker.describe()),
        Err(_) => None,
    };
    let runs = match via_sidecar(&state, "GET", "/v1/runs", None) {
        Some(Ok(value)) => value
            .get("runs")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default(),
        _ => workspace::list_runs(&root)
            .map(|runs| serde_json::to_value(runs).unwrap_or(Value::Array(Vec::new())))
            .ok()
            .and_then(|value| value.as_array().cloned())
            .unwrap_or_default(),
    };
    let history = match via_sidecar(&state, "GET", "/v1/history", None) {
        Some(Ok(value)) => value,
        _ => state.store.history(),
    };
    // Status is derived from the real lifecycle, not from a constant: `live`
    // means the sidecar answered the ready ticket, `failed` means startup was
    // attempted and produced an error, `replay` only when the operator asked for
    // a replay build, and `initializing` covers the window before either.
    let sidecar_error = state.sidecar_error.lock().ok().and_then(|guard| guard.clone());
    let forced_replay = std::env::var("RF_REPLAY_MODE")
        .map(|value| !value.trim().is_empty() && value.trim() != "0")
        .unwrap_or(false);
    let (mode, mode_label) = if sidecar_info.is_some() {
        ("live", "实时执行已连接")
    } else if forced_replay {
        ("replay", "历史事件回放")
    } else if sidecar_error.is_some() {
        ("failed", "运行时初始化失败")
    } else {
        ("initializing", "正在初始化")
    };
    let runtime_info = state
        .runtime
        .lock()
        .ok()
        .and_then(|guard| guard.as_ref().map(|runtime| runtime.describe()));
    Ok(json!({
        "app": {
            "name": "ResearchForge Desktop",
            "version": env!("CARGO_PKG_VERSION"),
            "mode": mode,
            "modeLabel": mode_label,
            "liveRuntime": mode == "live",
            "shell": "tauri2",
            "runtime": runtime_info,
        },
        "root": workspace::display_path(&root),
        "store": state.store.describe(),
        "history": history,
        "runs": runs,
        "sidecar": sidecar_info,
        "sidecarError": sidecar_error,
        "contract": { "schema": "rf.task.event.v1", "runtime": "openhands" },
    }))
}

/// Everything the diagnostics panel needs, with no credential material.
#[tauri::command]
fn runtime_info(state: tauri::State<'_, AppState>) -> R<Value> {
    let runtime = state
        .runtime
        .lock()
        .ok()
        .and_then(|guard| guard.as_ref().map(|runtime| runtime.describe()));
    let sidecar = state
        .sidecar
        .lock()
        .ok()
        .and_then(|guard| guard.as_ref().map(|worker| worker.describe()));
    let error = state.sidecar_error.lock().ok().and_then(|guard| guard.clone());
    let root = root_of(&state)?;
    let status = if sidecar.is_some() {
        "live"
    } else if error.is_some() {
        "failed"
    } else {
        "initializing"
    };
    Ok(json!({
        "status": status,
        "runtime": runtime,
        "sidecar": sidecar,
        "error": error,
        "workspaceRoot": workspace::display_path(&root),
        "pythonFromEnv": std::env::var("RF_PYTHON").ok().filter(|value| !value.trim().is_empty()),
        "apiKeyPresent": std::env::var("DEEPSEEK_API_KEY").map(|value| !value.trim().is_empty()).unwrap_or(false),
        "processId": std::process::id(),
        "capturedAtUnix": std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|delta| delta.as_secs()).unwrap_or(0),
    }))
}

/// Ask the shell to try the sidecar again without restarting the window.
#[tauri::command]
fn retry_sidecar(state: tauri::State<'_, AppState>) -> R<Value> {
    if state.sidecar.lock().map(|guard| guard.is_some()).unwrap_or(false) {
        return Ok(json!({ "ok": true, "already": true, "sidecar": state.sidecar.lock().ok().and_then(|guard| guard.as_ref().map(|worker| worker.describe())) }));
    }
    let root = root_of(&state)?;
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|path| path.parent().map(std::path::Path::to_path_buf))
        .unwrap_or_else(|| root.clone());
    let cwd = std::env::current_dir().unwrap_or_else(|_| root.clone());
    let python_runtime = runtime::locate(&exe_dir, &cwd)?;
    state.store.audit("runtime_resolved", &python_runtime.describe());
    if let Ok(mut guard) = state.runtime.lock() {
        *guard = Some(python_runtime.clone());
    }
    match sidecar::Sidecar::spawn(&root, &state.store.path("sidecar"), &python_runtime) {
        Ok(worker) => {
            let info = worker.describe();
            state.store.audit("sidecar_start", &info);
            if let Ok(mut guard) = state.sidecar.lock() {
                *guard = Some(worker);
            }
            if let Ok(mut guard) = state.sidecar_error.lock() {
                *guard = None;
            }
            Ok(json!({ "ok": true, "already": false, "sidecar": info }))
        }
        Err(err) => {
            state.store.audit("sidecar_start_failed", &json!({ "error": err, "retry": true }));
            if let Ok(mut guard) = state.sidecar_error.lock() {
                *guard = Some(err.clone());
            }
            Ok(json!({ "ok": false, "already": false, "error": err }))
        }
    }
}

#[tauri::command]
fn list_runs(state: tauri::State<'_, AppState>) -> R<Vec<RunInfo>> {
    let root = root_of(&state)?;
    if let Some(Ok(value)) = via_sidecar(&state, "GET", "/v1/runs", None) {
        if let Some(runs) = value.get("runs") {
            return serde_json::from_value(runs.clone()).map_err(|err| err.to_string());
        }
    }
    workspace::list_runs(&root)
}

#[tauri::command]
fn read_events(state: tauri::State<'_, AppState>, run_id: String) -> R<Value> {
    let root = root_of(&state)?;
    if let Some(result) = via_sidecar(&state, "GET", &format!("/v1/runs/{run_id}/events"), None) {
        let value = result?;
        state.store.audit(
            "read_events",
            &json!({"runId": run_id, "via": "sidecar", "records": value.get("records")}),
        );
        return Ok(value);
    }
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
    let body = json!({"runId": run_id, "title": title, "records": records, "state": task_state});
    if let Some(result) = via_sidecar(&state, "POST", "/v1/history/open", Some(body)) {
        let history = result?;
        state
            .store
            .audit("record_open", &json!({"runId": run_id, "records": records, "via": "sidecar"}));
        return Ok(history);
    }
    let history = state.store.record_open(&run_id, &title, records, &task_state)?;
    state
        .store
        .audit("record_open", &json!({"runId": run_id, "records": records}));
    Ok(history)
}

#[tauri::command]
fn load_history(state: tauri::State<'_, AppState>) -> R<Value> {
    if let Some(result) = via_sidecar(&state, "GET", "/v1/history", None) {
        return result;
    }
    Ok(state.store.history())
}

#[tauri::command]
fn clear_history(state: tauri::State<'_, AppState>) -> R<Value> {
    if let Some(result) = via_sidecar(&state, "POST", "/v1/history/clear", Some(json!({}))) {
        let history = result?;
        state.store.audit("clear_history", &json!({"via": "sidecar"}));
        return Ok(history);
    }
    state.store.clear_history()?;
    state.store.audit("clear_history", &json!({}));
    Ok(state.store.history())
}

#[tauri::command]
fn audit_tail(state: tauri::State<'_, AppState>, limit: Option<usize>) -> R<Value> {
    let limit = limit.unwrap_or(40);
    if let Some(result) = via_sidecar(&state, "GET", &format!("/v1/audit?limit={limit}"), None) {
        return result;
    }
    Ok(json!({ "entries": state.store.audit_tail(limit) }))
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
        sidecar: Mutex::new(None),
        sidecar_error: Mutex::new(None),
        runtime: Mutex::new(None),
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
    // Capture every panic (on any thread) before `panic="abort"` tears the
    // process down. A fatal crash then leaves a diagnostic artifact (message,
    // location and backtrace) instead of only a Windows Application Error
    // dialog. This hook never swallows the panic: it logs and lets the default
    // abort path continue unchanged.
    std::panic::set_hook(Box::new(|panic_info| {
        let payload = panic_info
            .payload()
            .downcast_ref::<&str>()
            .map(|s| s.to_string())
            .or_else(|| panic_info.payload().downcast_ref::<String>().cloned())
            .unwrap_or_else(|| "<non-string panic payload>".to_string());
        let location = panic_info
            .location()
            .map(|loc| format!("{}:{}:{}", loc.file(), loc.line(), loc.column()))
            .unwrap_or_else(|| "<unknown location>".to_string());
        let seconds = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_millis())
            .unwrap_or(0);
        let backtrace = std::backtrace::Backtrace::force_capture();
        let log_path = std::env::var("RF_PANIC_LOG")
            .unwrap_or_else(|_| "researchforge-desktop-panic.log".to_string());
        let entry = format!(
            "[RF-PANIC] epoch_ms={}\nmessage: {}\nlocation: {}\n\n{}\n\n",
            seconds, payload, location, backtrace
        );
        if let Some(parent) = std::path::Path::new(&log_path).parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let _ = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(&log_path)
            .and_then(|mut file| std::io::Write::write_all(&mut file, entry.as_bytes()));
    }));

    let app = tauri::Builder::default()
        // Folder picker for "open a local folder as a project". The webview only
        // gets the read-only directory chooser; reading the files themselves
        // still goes through the sidecar's validated project routes.
        .plugin(tauri_plugin_dialog::init())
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
                root: Mutex::new(root.clone()),
                live: Mutex::new(Vec::new()),
                sidecar: Mutex::new(None),
                sidecar_error: Mutex::new(None),
                runtime: Mutex::new(None),
            });

            // ---- Python sidecar -------------------------------------------
            // The sidecar owns the SQLite history/audit store and serves the
            // read-only workspace API behind a per-launch token. If it cannot
            // start we keep running on the in-process reader, but the reason is
            // surfaced in `bootstrap.sidecarError` rather than hidden.
            let state = app.state::<AppState>();
            // The interpreter is resolved explicitly: a shipping build runs the
            // Python that travelled with it, never one inherited from PATH.
            let exe_dir = std::env::current_exe()
                .ok()
                .and_then(|path| path.parent().map(std::path::Path::to_path_buf))
                .unwrap_or_else(|| root.clone());
            let cwd = std::env::current_dir().unwrap_or_else(|_| root.clone());
            match runtime::locate(&exe_dir, &cwd) {
                Ok(python_runtime) => {
                    let described = python_runtime.describe();
                    state.store.audit("runtime_resolved", &described);
                    let repo = python_runtime.repo.clone();
                    if let Ok(mut guard) = state.runtime.lock() {
                        *guard = Some(python_runtime.clone());
                    }
                    match sidecar::Sidecar::spawn(
                        &root,
                        &state.store.path("sidecar"),
                        &python_runtime,
                    ) {
                        Ok(worker) => {
                            let info = worker.describe();
                            state.store.audit("sidecar_start", &info);
                            if let Ok(mut guard) = state.sidecar.lock() {
                                *guard = Some(worker);
                            }
                        }
                        Err(err) => {
                            state.store.audit(
                                "sidecar_start_failed",
                                &json!({
                                    "error": err,
                                    "python": described,
                                    "repo": repo.display().to_string(),
                                }),
                            );
                            if let Ok(mut guard) = state.sidecar_error.lock() {
                                *guard = Some(err);
                            }
                        }
                    }
                }
                Err(err) => {
                    state.store.audit("runtime_unavailable", &json!({ "error": err }));
                    if let Ok(mut guard) = state.sidecar_error.lock() {
                        *guard = Some(err);
                    }
                }
            }

            // ---- window ---------------------------------------------------
            // The window is built here (not from tauri.conf.json) so the WebView2
            // data directory can be redirected with `RF_WEBVIEW_DATA_DIR`. On a
            // normal install the default `%LOCALAPPDATA%\<identifier>` is used.
            let data_dir = std::env::var("RF_WEBVIEW_DATA_DIR")
                .ok()
                .map(|dir| dir.trim().to_string())
                .filter(|dir| !dir.is_empty());
            let saved = state
                .store
                .path("window_state.json")
                .pipe_read_json();
            let mut window = tauri::WebviewWindowBuilder::new(
                app,
                "main",
                tauri::WebviewUrl::App("index.html".into()),
            )
            .title("ResearchForge · 科研工作台")
            .inner_size(
                saved.get("width").and_then(Value::as_f64).unwrap_or(1500.0),
                saved.get("height").and_then(Value::as_f64).unwrap_or(940.0),
            )
            .min_inner_size(1180.0, 720.0)
            .resizable(true)
            .theme(Some(tauri::Theme::Dark));
            match (
                saved.get("x").and_then(Value::as_f64),
                saved.get("y").and_then(Value::as_f64),
            ) {
                (Some(x), Some(y)) => window = window.position(x, y),
                _ => window = window.center(),
            }
            if let Some(dir) = data_dir {
                window = window.data_directory(PathBuf::from(dir));
            }
            window.build()?;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            bootstrap,
            runtime_info,
            retry_sidecar,
            list_runs,
            read_events,
            list_files,
            preview_file,
            record_open,
            load_history,
            clear_history,
            audit_tail,
            set_workspace_root,
            request_stop,
            host_info,
            list_projects,
            create_project,
            search_projects,
            update_project,
            clone_project,
            project_context,
            list_project_memory,
            add_project_memory,
            list_project_risks,
            add_project_risk,
            set_project_risk_status,
            project_budget,
            search_literature,
            list_literature_works,
            fetch_literature_by_doi,
            list_literature_search_history,
            list_literature_notes,
            add_literature_note,
            update_literature_note,
            remove_literature_note,
            read_literature,
            upload_literature_document,
            list_tasks,
            get_task,
            start_run,
            approve_run,
            deny_run,
            cancel_run,
            list_market,
            install_market,
            remove_market,
            set_extension_state,
            list_skills,
            mcp_status,
            sidecar_request,
            thesis_create,
            thesis_load,
            thesis_save_chapter,
            thesis_set_template,
            thesis_export,
            thesis_search,
            rc22_call,
            thesis_verify,
            thesis_import_records,
            thesis_export_records,
            thesis_claims,
            thesis_add_claim,
            thesis_comments,
            thesis_add_comment,
            thesis_resolve_comment,
            list_research_runs,
            start_research_run,
            load_research_run,
            resume_research_run,
            cancel_research_run,
            list_research_commands,
            run_research_command,
            cancel_research_command,
            list_capabilities,
            execute_capability,
            thesis_diff,
            thesis_outline,
            thesis_write_chapter,
            project_pdf,
            project_pdf_bytes,
            list_approvals,
            decide_approval,
            load_agent_profile,
            save_agent_profile,
            list_project_files,
            read_project_file,
            write_project_file,
            rename_project_file,
            delete_project_file,
            start_agent_run,
            agent_run_action,
            list_conversations,
            create_conversation,
            get_conversation,
            send_conversation_message,
            confirm_conversation_plan,
            list_agents,
            get_agent,
            run_agent,
            stream_task_events,
            get_provider_status,
            set_provider_config,
            test_provider_connection
        ])
        .build(tauri::generate_context!())
        .expect("error while building ResearchForge Desktop");

    app.run(|handle, event| match event {
        tauri::RunEvent::WindowEvent { label, event: tauri::WindowEvent::CloseRequested { .. }, .. } => {
            // Persist geometry before the window disappears (P0C-12) and stop the
            // sidecar immediately so closing the UI never orphans Python (P0C-14).
            if let Some(state) = handle.try_state::<AppState>() {
                if let Some(window) = handle.get_webview_window(&label) {
                    let size = window.inner_size().ok();
                    let position = window.outer_position().ok();
                    let record = json!({
                        "width": size.map(|s| s.width),
                        "height": size.map(|s| s.height),
                        "x": position.map(|p| p.x),
                        "y": position.map(|p| p.y),
                        "savedAt": store::now_ms(),
                    });
                    let _ = std::fs::write(
                        state.store.path("window_state.json"),
                        serde_json::to_string_pretty(&record).unwrap_or_default(),
                    );
                }
                let killed = shutdown_sidecar(&state);
                if !killed.is_empty() {
                    state.store.audit("sidecar_stop_on_close", &json!({"pids": killed}));
                }
            }
        }
        tauri::RunEvent::Exit => {
            if let Some(state) = handle.try_state::<AppState>() {
                shutdown_sidecar(&state);
            }
        }
        _ => {}
    });
}
