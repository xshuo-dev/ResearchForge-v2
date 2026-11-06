# Launch ResearchForge Desktop, capture its window, then close it.
#
# P0-C acceptance evidence: proves the Tauri window really opens and shows the
# captured pixels. State, WebView2 data and screenshots all stay inside the
# repository; nothing is written to the user profile.

param(
  [string]$Exe = "E:\ResearchForge\desktop\src-tauri\target\release\researchforge-desktop.exe",
  [string]$Out = "E:\ResearchForge\evidence\screenshots\desktop.png",
  [int]$WaitSeconds = 14
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

$env:RF_WORKSPACES_ROOT = "E:\ResearchForge\workspaces"
$env:RF_STATE_DIR = "E:\ResearchForge\.tools\desktop-state"
$env:RF_WEBVIEW_DATA_DIR = "E:\ResearchForge\.tools\webview2"

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Out) | Out-Null

Add-Type @"
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class Win32 {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdcBlt, uint flags);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern int GetWindowTextLength(IntPtr hWnd);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
  [DllImport("user32.dll")] public static extern IntPtr GetWindow(IntPtr hWnd, uint cmd);

  public delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);

  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr lParam);

  public static List<string> Titled() {
    var list = new List<string>();
    EnumWindows((h, l) => {
      int len = GetWindowTextLength(h);
      if (len > 0) {
        var sb = new StringBuilder(len + 1);
        GetWindowText(h, sb, sb.Capacity);
        list.Add(h.ToInt64().ToString() + "|" + (IsWindowVisible(h) ? "v" : "h") + "|" + sb.ToString());
      }
      return true;
    }, IntPtr.Zero);
    return list;
  }

  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

$proc = Start-Process -FilePath $Exe -PassThru -RedirectStandardError "E:\ResearchForge\.tools\desktop.err.log"
Write-Host "launched pid=$($proc.Id)"

$deadline = (Get-Date).AddSeconds($WaitSeconds)
$handle = [IntPtr]::Zero
$title = ""
while ((Get-Date) -lt $deadline) {
  Start-Sleep -Milliseconds 700
  if ($proc.HasExited) {
    Write-Host "process exited early: code=$($proc.ExitCode)"
    Get-Content "E:\ResearchForge\.tools\desktop.err.log" -ErrorAction SilentlyContinue | Select-Object -Last 12
    exit 2
  }
  foreach ($row in [Win32]::Titled()) {
    $parts = $row.Split("|")
    if ($parts[2] -like "*ResearchForge*") { $handle = [IntPtr][int64]$parts[0]; $title = $parts[2]; break }
  }
  if ($handle -ne [IntPtr]::Zero) { break }
}
if ($handle -eq [IntPtr]::Zero) {
  Write-Host "no ResearchForge window appeared; windows seen:"
  [Win32]::Titled() | Select-Object -First 15
  Get-Content "E:\ResearchForge\.tools\desktop.err.log" -ErrorAction SilentlyContinue | Select-Object -Last 12
  if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
  exit 3
}

Write-Host "window handle=$handle title=$title"
[Win32]::ShowWindow($handle, 5) | Out-Null
[Win32]::SetForegroundWindow($handle) | Out-Null
Start-Sleep -Seconds 3

$rect = New-Object Win32+RECT
[Win32]::GetWindowRect($handle, [ref]$rect) | Out-Null
$width = $rect.Right - $rect.Left
$height = $rect.Bottom - $rect.Top
Write-Host "window rect=${width}x${height} at $($rect.Left),$($rect.Top)"

$bitmap = New-Object System.Drawing.Bitmap($width, $height)
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$hdc = $graphics.GetHdc()
$ok = [Win32]::PrintWindow($handle, $hdc, 2)
$graphics.ReleaseHdc($hdc)
$graphics.Dispose()
Write-Host "PrintWindow=$ok"
$bitmap.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bitmap.Dispose()
Write-Host "saved $Out ($((Get-Item $Out).Length) bytes)"

Start-Sleep -Seconds 2
try { $proc.CloseMainWindow() | Out-Null; Start-Sleep -Seconds 2 } catch { }
if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
Write-Host "closed"
exit 0
