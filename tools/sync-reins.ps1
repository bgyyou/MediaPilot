<#
.SYNOPSIS
    Sync MediaPilot reins from .harness/reins/ into mavis daemon as
    global agents (kebab-case names).

.DESCRIPTION
    Source of truth: `.harness/reins/dev.{be,fe,qa}/agent.md` (committed
    to git).

    mavis daemon does not auto-discover project reins, so we mirror each
    rein into a global agent at `~/.mavis/agents/mediapilot-{be,fe,qa}/`
    and call the daemon's HTTP PATCH endpoint to register the prompt.

    Why kebab-case: mavis agent names must satisfy `[a-z][a-z0-9_-]+`,
    <=20 chars. So `dev.be` becomes `mediapilot-be`. The mapping is
    documented in each agent's prompt header.

.PARAMETER Mode
    register (default) — create agent if missing, then PATCH prompt
    diff         — show what would change, do nothing
    unregister  — delete the global agents (keeps .harness/reins/)

.EXAMPLE
    pwsh tools/sync-reins.ps1
    pwsh tools/sync-reins.ps1 -Mode diff
    pwsh tools/sync-reins.ps1 -Mode unregister
#>

[CmdletBinding()]
param(
    [ValidateSet("register", "diff", "unregister")]
    [string]$Mode = "register"
)

$ErrorActionPreference = "Stop"

$RepoRoot   = (Resolve-Path "$PSScriptRoot\..").Path
$ReinsDir   = Join-Path $RepoRoot ".harness\reins"
$Python     = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1).Source
$SyncScript = Join-Path $PSScriptRoot "sync-reins-helper.py"

if (-not (Test-Path $ReinsDir)) {
    throw "Reins dir not found: $ReinsDir"
}
if (-not $Python) {
    throw "python not on PATH"
}
if (-not (Test-Path $SyncScript)) {
    throw "helper script missing: $SyncScript"
}

Write-Host "[sync] Mode=$Mode"
& $Python $SyncScript --mode $Mode --reins-dir $ReinsDir