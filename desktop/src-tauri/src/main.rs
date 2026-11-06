// Prevents an extra console window on Windows in release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    // `--selftest` exercises the whole data layer (workspace discovery, event
    // parsing, file listing, previews) without opening a window, so the build
    // report can prove the backend works head-lessly and reproducibly.
    if std::env::args().any(|arg| arg == "--selftest") {
        let root = std::env::args()
            .skip_while(|arg| arg != "--selftest")
            .nth(1)
            .filter(|arg| !arg.starts_with("--"));
        match researchforge_desktop_lib::selftest(root) {
            Ok(value) => {
                println!("{}", serde_json::to_string_pretty(&value).unwrap_or_default());
                std::process::exit(0);
            }
            Err(err) => {
                eprintln!("selftest failed: {err}");
                std::process::exit(1);
            }
        }
    }

    researchforge_desktop_lib::run();
}
