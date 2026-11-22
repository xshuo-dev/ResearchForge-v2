# RC1 isolated-distribution acceptance orchestrator.
#
# Copy the built bundle out of the repository into a standalone directory, then
# launch the shipped EXE as a DIRECT child of this shell (Start-Process) so the
# packaged sidecar interpreter is not filesystem-restricted. The Python driver
# (rc1_acceptance.py) only drives the window over WebView2 CDP and writes
# evidence under E:\ResearchForge\evidence.
#
# No RF_* environment variables are set. No repository, dev .venv or system
# Python is used by the shipped app.

$ErrorActionPreference = "Stop"

$REPO     = "E:\ResearchForge"
$DIST     = Join-Path $REPO "dist\ResearchForge-0.1.1-rc1-win-x64"
$ISO_ROOT = "E:\rf-rc1-accept"
$ISOLATED = Join-Path $ISO_ROOT "ResearchForge-0.1.1-rc1-win-x64"
$PY       = Join-Path $REPO ".venv\Scripts\python.exe"
$DRIVER   = Join-Path $REPO "apps\desktop\scripts\rc1_acceptance.py"
$LOGS     = Join-Path $REPO "evidence\logs"
$EVIDENCE = Join-Path $REPO "evidence\rc1_acceptance.json"

function Get-FreePort {
    $l = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    $l.Start()
    $port = $l.LocalEndpoint.Port
    $l.Stop()
    return $port
}

function Kill-Stale {
    $isoLower = $ISOLATED.ToLower()
    $procs = Get-CimInstance Win32_Process -Filter "Name='researchforge-desktop.exe'" -ErrorAction SilentlyContinue
    foreach ($p in $procs) {
        if ($p.ExecutablePath -and $p.ExecutablePath.ToLower().StartsWith($isoLower)) {
            & taskkill /T /F /PID $p.ProcessId 2>&1 | Out-Null
        }
    }
    Start-Sleep -Seconds 1
}

function Start-App {
    param([int]$Port, [string]$LogOut, [string]$LogErr)
    $env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = "--remote-debugging-port=$Port"
    $env:OPENHANDS_SUPPRESS_BANNER = "1"
    $exe = Join-Path $ISOLATED "researchforge-desktop.exe"
    $proc = Start-Process -FilePath $exe -WorkingDirectory $ISOLATED -PassThru `
        -WindowStyle Hidden -RedirectStandardOutput $LogOut -RedirectStandardError $LogErr
    # The child already inherited the env; clear it from this session.
    Remove-Item Env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS -ErrorAction SilentlyContinue
    Remove-Item Env:OPENHANDS_SUPPRESS_BANNER -ErrorAction SilentlyContinue
    return $proc
}

function Stop-App {
    param($Proc)
    if ($Proc -and -not $Proc.HasExited) {
        & taskkill /T /F /PID $Proc.Id 2>&1 | Out-Null
        try { $Proc.WaitForExit(10000) } catch {}
    }
}

New-Item -ItemType Directory -Path $LOGS -Force | Out-Null

# ---- 0. isolate the bundle (robocopy, not Python) ----
Write-Host "[orchestrator] robocopy dist -> isolated"
robocopy $DIST $ISOLATED /E /NFL /NDL /NJH /NJS /NP /R:1 /W:1 | Out-Null
New-Item -ItemType Directory -Path (Join-Path $ISOLATED "workspaces") -Force | Out-Null
Write-Host "[orchestrator] isolated = $ISOLATED"

$rfKeys = @(Get-ChildItem Env: | Where-Object { $_.Name -like "RF_*" } | ForEach-Object { $_.Name })
Write-Host "[orchestrator] RF_* keys in this shell: $($rfKeys -join ', ')"

# ---- 1. phase 1: create + save + search + export ----
Write-Host "[orchestrator] phase 1 starting"
Kill-Stale
$port1 = Get-FreePort
# UTC epoch captured manually (Get-Date -UFormat %s returns local-time epoch in -File context).
$t0 = [double]((Get-Date).ToUniversalTime().Subtract([DateTime]::new(1970,1,1,0,0,0,[DateTimeKind]::Utc)).TotalSeconds)
$log1o = Join-Path $LOGS "rc1_app_phase1.out.log"
$log1e = Join-Path $LOGS "rc1_app_phase1.err.log"
$proc1 = Start-App -Port $port1 -LogOut $log1o -LogErr $log1e
Write-Host "[orchestrator] phase 1 app pid=$($proc1.Id) port=$port1"
& $PY $DRIVER --phase 1 --port $port1 --t0 $t0
$rc1 = $LASTEXITCODE
Stop-App -Proc $proc1
Write-Host "[orchestrator] phase 1 driver exit=$rc1"

# ---- 2. phase 2: restart + persistence ----
Write-Host "[orchestrator] phase 2 starting"
Kill-Stale
$port2 = Get-FreePort
$log2o = Join-Path $LOGS "rc1_app_phase2.out.log"
$log2e = Join-Path $LOGS "rc1_app_phase2.err.log"
$proc2 = Start-App -Port $port2 -LogOut $log2o -LogErr $log2e
Write-Host "[orchestrator] phase 2 app pid=$($proc2.Id) port=$port2"
& $PY $DRIVER --phase 2 --port $port2
$rc2 = $LASTEXITCODE
Stop-App -Proc $proc2
Write-Host "[orchestrator] phase 2 driver exit=$rc2"

# ---- 3. finalize: verify docx, read db, compute ok ----
Write-Host "[orchestrator] finalize"
& $PY $DRIVER --finalize
$rcf = $LASTEXITCODE
Write-Host "[orchestrator] finalize exit=$rcf"
Write-Host "[orchestrator] evidence = $EVIDENCE"
exit $rcf
