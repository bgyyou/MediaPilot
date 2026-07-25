# Detached start helper: launches start-backend.ps1 in a way that survives parent exit
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = "powershell.exe"
$psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"C:\Users\19802\Desktop\ClaudeCodeTest\MediaPilot\start-backend.ps1`""
$psi.WorkingDirectory = "C:\Users\19802\Desktop\ClaudeCodeTest\MediaPilot"
$psi.UseShellExecute = $true
$psi.WindowStyle = "Hidden"
$psi.CreateNoWindow = $true

# Use Start-Process with PassThru to get the PID, then $proc.WaitForExit() optionally
$proc = [System.Diagnostics.Process]::Start($psi)

# Give the script up to 90s to finish (it has 10s health probe loop + ~10s ARQ Redis retry + startup overhead)
$exited = $proc.WaitForExit(90000)
Write-Host ("Script process exited: " + $exited)
if (-not $exited) {
    Write-Host "Script still running after 25s — it's probably hung in the health probe loop. Killing it."
    $proc.Kill()
    exit 2
}
Write-Host ("Script exit code: " + $proc.ExitCode)
exit $proc.ExitCode
