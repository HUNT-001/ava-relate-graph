# Demo: script and storyboard

Target length 1:55 (hard limit 2:00). Record at 1920x1080, terminal font 18 pt or larger, one dark theme throughout.

## Before recording

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -q            # 15 passed
```

`scripts/demo.ps1` runs every terminal shot in order on a copy of the store and pauses after each one. The agent shot (scene 5) uses `.mcp.json`, which points at `store/ava.rl` itself. If `link_issue` writes there during recording, run `git checkout store/ava.rl` afterwards.

## Storyboard

| # | Time | Screen | What I say |
|---|---|---|---|
| 1 | 0:00–0:12 | README header, then `fixtures/` tree | "AVA compares a RISC-V core against Spike, one instruction at a time, and writes a bug report per run. After a week, that's a pile of JSON. I turned it into a graph in Relate." |
| 2 | 0:12–0:35 | `ask clusters`, then `show d31618` | "Three runs, three reports, one bug: a `mul` write-back mismatch. The signature is what ties them together. One command gives me every occurrence and how to reproduce it." |
| 3 | 0:35–0:55 | `ask blindspots`, then `ask untested` | "These are real Ibex vs Spike runs from AVA. They have no mismatches, but the graph shows what was never checked. Ibex's trace doesn't report CSRs, privilege or traps, and `ecall`, `fence` and `andi` were never executed." |
| 4 | 0:55–1:10 | `ask issues` | "AVA's 287 commits, 76 issues and 124 PRs live in the same store. Commits reference issues, PRs close them, and the real runs point at the commit they were recorded at." |
| 5 | 1:10–1:35 | Claude Code in the repo, `ava-graph` tools loaded. Prompt: *"Which bugs have no issue? Link the worst one to HUNT-001/ava-relate-graph#1."* | "The questions are also an MCP server, so a coding agent can ask them too. It finds the untracked `mul` bug and links it. Its Cypher access is read-only, so the link is the only thing it can write." |
| 6 | 1:35–1:55 | README "What I measured" (agent chart), then `store/ava.rl` in the file tree and the repo URL | "I measured it on 90 agent runs: same answers, a third of the turns and tokens. It does not make the agent smarter at this scale, it makes it cheaper. Everything lives in one Relate file, committed next to the data." |

## Checklist

- Under 2:00, and no screen shows a token, a path under `C:\Users`, or a notification
- Scene 3 says plainly that the real runs have no mismatches; the bug clusters come from synthetic fixtures
- Upload as unlisted on YouTube and paste the link into Devpost and the README
