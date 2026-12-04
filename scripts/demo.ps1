# Demo run for the video. Works on a copy of the committed store, so recording
# never changes store/ava.rl. Run from the repo root with the venv active.
$ErrorActionPreference = "Stop"
$db = Join-Path $env:TEMP "ava-demo.rl"
Copy-Item store/ava.rl $db -Force
function Step($title, [string[]]$cmd) {
    Write-Host "`n>>> $title" -ForegroundColor Cyan
    Write-Host "avag $($cmd -join ' ')" -ForegroundColor DarkGray
    avag --store $db @cmd
    Read-Host "(enter)" | Out-Null
}
Step "Same bug, three nights" @("ask", "clusters")
Step "Every occurrence, with the repro command" @("show", "d31618")
Step "Nobody has filed it yet" @("ask", "untracked")
Step "Real Ibex vs Spike: what was never compared" @("ask", "blindspots")
Step "Instructions no run has executed" @("ask", "untested")
Step "AVA's issue history in the same graph" @("ask", "issues")
Step "Track it" @("link", "d31618", "HUNT-001/ava-relate-graph#1", "--title", "mul rd_val write-back mismatch")
Step "Now tracked" @("ask", "clusters")
