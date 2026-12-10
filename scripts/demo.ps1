# Demo run for the video. Works on copies of the committed stores, so recording
# never changes store/*.rl. Run from the repo root with the venv active.
$ErrorActionPreference = "Stop"
$db = Join-Path $env:TEMP "ava-demo.rl"
$camp = Join-Path $env:TEMP "campaign-demo.rl"
Copy-Item store/ava.rl $db -Force
Copy-Item store/campaign.rl $camp -Force
function Step($store, $title, [string[]]$cmd) {
    Write-Host "`n>>> $title" -ForegroundColor Cyan
    Write-Host "avag $($cmd -join ' ')" -ForegroundColor DarkGray
    avag --store $store @cmd
    Read-Host "(enter)" | Out-Null
}
# scene 2: the brief, on the 384-run campaign
Step $camp "One page: what changed, what is broken, what nobody tracks" @("brief")
# scene 3: one bug that came back after its issue was closed
Step $camp "A bug that came back after its issue was closed" @("ask", "returned")
Step $camp "Every occurrence, with the repro command" @("show", "144eab")
Step $camp "One signature, two corruption patterns" @("ask", "variants")
# scene 5: blast radius, what a fix in the multiplier block can touch
Step $camp "Which bugs to re-check after a mulh fix" @("blast", "mulh")
Step $camp "Fail a nightly on a bug that came back" @("check")
# scene 4: the real Ibex vs Spike runs and AVA's own issue history
Step $db "Real Ibex vs Spike: what was never compared" @("ask", "blindspots")
Step $db "AVA's issue history in the same graph" @("ask", "issues")
# scene 5 is Claude Code in the repo (see docs/DEMO.md); this step is what it does
Step $db "Track it" @("link", "d31618", "HUNT-001/ava-relate-graph#1", "--title", "mul rd_val write-back mismatch")
Step $db "Now tracked" @("ask", "clusters")
