//! Local persistence for the desktop shell.
//!
//! Three small files live in one directory:
//!
//! * `config.json`  – where the workspaces root is, so a restart finds it again
//! * `history.json` – the local task history (which runs were opened, when, how often)
//! * `audit.jsonl`  – append-only record of every preview/stop request
//!
//! Nothing here ever writes inside a research workspace, so opening a run can
//! never alter the evidence it is displaying.

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

use serde_json::{json, Value};

const HISTORY_VERSION: u64 = 1;

pub struct Store {
    pub dir: PathBuf,
    pub degraded: bool,
}

impl Store {
    /// Try `preferred`; if it cannot be created, fall back to a temp directory.
    pub fn open(preferred: PathBuf, fallback: PathBuf) -> Store {
        for (dir, degraded) in [(preferred, false), (fallback, true)] {
            if fs::create_dir_all(&dir).is_err() {
                continue;
            }
            let probe = dir.join(".probe");
            match fs::write(&probe, b"ok") {
                Ok(_) => {
                    let _ = fs::remove_file(&probe);
                    return Store { dir, degraded };
                }
                Err(_) => continue,
            }
        }
        Store {
            dir: std::env::temp_dir().join("researchforge-desktop-degraded"),
            degraded: true,
        }
    }

    pub fn path(&self, name: &str) -> PathBuf {
        self.dir.join(name)
    }

    fn read_json(&self, name: &str) -> Option<Value> {
        let text = fs::read_to_string(self.path(name)).ok()?;
        serde_json::from_str(&text).ok()
    }

    fn write_json(&self, name: &str, value: &Value) -> Result<(), String> {
        fs::create_dir_all(&self.dir).map_err(|e| format!("cannot create store dir: {e}"))?;
        let text = serde_json::to_string_pretty(value).map_err(|e| e.to_string())?;
        let tmp = self.path(&format!("{name}.tmp"));
        fs::write(&tmp, text).map_err(|e| format!("cannot write {name}: {e}"))?;
        fs::rename(&tmp, self.path(name)).map_err(|e| format!("cannot replace {name}: {e}"))
    }

    pub fn config_root(&self) -> Option<String> {
        self.read_json("config.json")?
            .get("workspacesRoot")?
            .as_str()
            .map(str::to_string)
    }

    pub fn set_config_root(&self, root: &str) -> Result<(), String> {
        let mut config = self.read_json("config.json").unwrap_or_else(|| json!({}));
        config["workspacesRoot"] = json!(root);
        self.write_json("config.json", &config)
    }

    pub fn history(&self) -> Value {
        self.read_json("history.json").unwrap_or_else(|| {
            json!({ "version": HISTORY_VERSION, "entries": [] })
        })
    }

    /// Insert or bump one history entry. Most recent first.
    pub fn record_open(&self, run_id: &str, title: &str, records: u64, state: &str) -> Result<Value, String> {
        let mut history = self.history();
        let entries = history["entries"].as_array().cloned().unwrap_or_default();
        let now = now_ms();
        let mut updated: Vec<Value> = Vec::new();
        let mut previous_count = 0u64;
        for entry in entries {
            if entry.get("runId").and_then(Value::as_str) == Some(run_id) {
                previous_count = entry.get("openCount").and_then(Value::as_u64).unwrap_or(0);
                continue;
            }
            updated.push(entry);
        }
        updated.insert(
            0,
            json!({
                "runId": run_id,
                "title": title,
                "openedAt": now,
                "openCount": previous_count + 1,
                "records": records,
                "state": state,
            }),
        );
        updated.truncate(50);
        history["version"] = json!(HISTORY_VERSION);
        history["entries"] = Value::Array(updated);
        self.write_json("history.json", &history)?;
        Ok(history)
    }

    pub fn clear_history(&self) -> Result<(), String> {
        self.write_json("history.json", &json!({"version": HISTORY_VERSION, "entries": []}))
    }

    /// Append one audit line. Failures are reported, never fatal.
    pub fn audit(&self, action: &str, detail: &Value) {
        let line = json!({
            "ts": now_ms(),
            "action": action,
            "detail": detail,
        });
        let path = self.path("audit.jsonl");
        if let Ok(mut file) = fs::OpenOptions::new().create(true).append(true).open(path) {
            let _ = writeln!(file, "{line}");
        }
    }

    pub fn audit_tail(&self, limit: usize) -> Vec<Value> {
        let text = match fs::read_to_string(self.path("audit.jsonl")) {
            Ok(text) => text,
            Err(_) => return Vec::new(),
        };
        let mut lines: Vec<Value> = text
            .lines()
            .filter_map(|line| serde_json::from_str::<Value>(line).ok())
            .collect();
        if lines.len() > limit {
            lines = lines.split_off(lines.len() - limit);
        }
        lines
    }

    pub fn describe(&self) -> Value {
        json!({
            "dir": self.dir.to_string_lossy(),
            "degraded": self.degraded,
            "configExists": Path::new(&self.path("config.json")).is_file(),
            "historyExists": Path::new(&self.path("history.json")).is_file(),
        })
    }
}

pub fn now_ms() -> u64 {
    use std::time::{SystemTime, UNIX_EPOCH};
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_store(tag: &str) -> Store {
        let dir = std::env::temp_dir().join(format!("rf-store-test-{tag}-{}", now_ms()));
        Store::open(dir.clone(), dir)
    }

    #[test]
    fn history_round_trips_and_counts_reopens() {
        let store = temp_store("history");
        assert_eq!(store.history()["entries"].as_array().unwrap().len(), 0);
        store.record_open("p0b-experiment", "科研实验", 31, "completed").unwrap();
        store.record_open("p0b-experiment", "科研实验", 31, "completed").unwrap();
        let history = store.history();
        let entries = history["entries"].as_array().unwrap();
        assert_eq!(entries.len(), 1, "same run must not duplicate");
        assert_eq!(entries[0]["openCount"].as_u64().unwrap(), 2);
    }

    #[test]
    fn history_is_most_recent_first() {
        let store = temp_store("order");
        store.record_open("a", "A", 1, "completed").unwrap();
        store.record_open("b", "B", 1, "completed").unwrap();
        let history = store.history();
        let entries = history["entries"].as_array().unwrap();
        assert_eq!(entries[0]["runId"].as_str().unwrap(), "b");
    }

    #[test]
    fn config_root_round_trips() {
        let store = temp_store("config");
        assert!(store.config_root().is_none());
        store.set_config_root("E:/ResearchForge/workspaces").unwrap();
        assert_eq!(store.config_root().unwrap(), "E:/ResearchForge/workspaces");
    }

    #[test]
    fn audit_tail_returns_last_entries() {
        let store = temp_store("audit");
        for i in 0..5 {
            store.audit("preview", &json!({"i": i}));
        }
        let tail = store.audit_tail(2);
        assert_eq!(tail.len(), 2);
        assert_eq!(tail[1]["detail"]["i"].as_u64().unwrap(), 4);
    }
}
