# RC2 30-minute stability watch for the isolated distribution.
#
# Launches the shipped EXE as a DIRECT child of this top-level shell (Start-Process)
# so the packaged sidecar interpreter is unrestricted, then verifies the window
# stays alive and the sidecar stays live for DURATION seconds. Writes a JSON
# report under E:\ResearchForge\evidence.

$ErrorActionPreference = "Stop"

$REPO     = "E:\ResearchForge"
$ISOLATED = "E:\rf-rc2-accept\ResearchForge-0.1.2-rc1-win-x64"
$PY       = Join-Path $REPO ".venv\Scripts\python.exe"
$PROBE    = Join-Path $REPO "apps\desktop\scripts\rc2_stability_probe.py"
$LOGS     = Join-Path $REPO "evidence\logs"
$REPORT   = Join-Path $REPO "evidence\rc2_stability.json"
$DURATION = 1800
$INTERVAL = 30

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

New-Item -ItemType Directory -Path $LOGS -Force | Out-Null
Kill-Stale

$port = Get-FreePort
$logOut = Join-Path $LOGS "rc2_stability.out.log"
$logErr = Join-Path $LOGS "rc2_stability.err.log"
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = "--remote-debugging-port=$port"
$proc = Start-Process -FilePath (Join-Path $ISOLATED "researchforge-desktop.exe") `
    -WorkingDirectory $ISOLATED -PassThru -WindowStyle Hidden `
    -RedirectStandardOutput $logOut -RedirectStandardError $logErr
Remove-Item Env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS -ErrorAction SilentlyContinue

$startUtc = [double]((Get-Date).ToUniversalTime().Subtract([DateTime]::new(1970,1,1,0,0,0,[DateTimeKind]::Utc)).TotalSeconds)
$wallStart = Get-Date
$checks = @()
$probeCount = 0
$crashSeconds = $null
$crashChips = $null

Write-Host "[stability] pid=$($proc.Id) port=$port duration=${DURATION}s"

while (((Get-Date) - $wallStart).TotalSeconds -lt $DURATION) {
    Start-Sleep -Seconds $INTERVAL
    $elapsed = [math]::Round(((Get-Date) - $wallStart).TotalSeconds, 1)
    if ($proc.HasExited) {
        $crashSeconds = $elapsed
        Write-Host "[stability] CRASH at ${elapsed}s"
        break
    }
    # Probe the renderer every 2nd check (60s).
    if (($checks.Count % 2) -eq 0) {
        try {
            $out = & $PY $PROBE $port 2>$null | Out-String
            $probeCount++
            $checks += [pscustomobject]@{ elapsed_s = $elapsed; live = (($out -match '"live": true') -or ($out -match '"live":true')) }
        } catch {
            $checks += [pscustomobject]@{ elapsed_s = $elapsed; live = $false; probe_error = $_.Exception.Message }
        }
    } else {
        $checks += [pscustomobject]@{ elapsed_s = $elapsed; live = $null }
    }
}

$alive = -not $proc.HasExited
# stop the app cleanly
if (-not $proc.HasExited) {
    & taskkill /T /F /PID $proc.Id 2>&1 | Out-Null
    try { $proc.WaitForExit(10000) } catch {}
}

$wallEnd = Get-Date
$liveChecks = @($checks | Where-Object { $null -ne $_.live -and $_.live })
$reportData = [ordered]@{
    duration_s        = $DURATION
    actually_ran_s    = [math]::Round((($wallEnd) - $wallStart).TotalSeconds, 1)
    started_utc       = $startUtc
    pid               = $proc.Id
    cdp_port          = $port
    survived          = $alive
    crash_seconds     = $crashSeconds
    checks_total      = $checks.Count
    checks_probed     = $probeCount
    checks_live        = $liveChecks.Count
    log_out           = $logOut
    log_err           = $logErr
}
$reportData | ConvertTo-Json -Depth 4 | Set-Content -Path $REPORT -Encoding UTF8
Write-Host "[stability] survived=$alive ran=$($reportData.actually_ran_s)s checks=$($checks.Count) live=$($liveChecks.Count)"
Write-Host "[stability] report = $REPORT"
exit 0


