# ResearchForge Desktop — build environment
#
# Dot-source this before any cargo / tauri / npm command:
#     . .\desktop\scripts\dev-env.ps1
#
# The toolchain is installed *inside the repository* (`.tools/`) instead of the
# user profile, so the whole build is self-contained and removing `.tools/`
# fully uninstalls it without touching system or user-wide settings.

$env:RUSTUP_HOME = 'E:\ResearchForge\.tools\rustup'
$env:CARGO_HOME = 'E:\ResearchForge\.tools\cargo'
$env:RUSTUP_DIST_SERVER = 'https://rsproxy.cn'
$env:RUSTUP_UPDATE_ROOT = 'https://rsproxy.cn/rustup'
$env:npm_config_cache = 'E:\ResearchForge\.tools\npm-cache'
$env:RF_WORKSPACES_ROOT = 'E:\ResearchForge\workspaces'
$env:PATH = "$env:CARGO_HOME\bin;$env:PATH"

Write-Host "rust:  $(& "$env:CARGO_HOME\bin\rustc.exe" --version)"
Write-Host "cargo: $(& "$env:CARGO_HOME\bin\cargo.exe" --version)"
Write-Host "node:  $(node --version)"
