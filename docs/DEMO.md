# Demo: script and storyboard

Target length 1:55 (hard limit 2:00). Record at 1920x1080, terminal font 18 pt or larger, one dark theme throughout.

## Before recording

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -q            # 29 passed
```

`scripts/demo.ps1` runs every terminal shot in order on a copy of the store and pauses after each one. The agent shot (scene 5) uses `.mcp.json`, which points at `store/ava.rl` itself. If `link_issue` writes there during recording, run `git checkout store/ava.rl` afterwards (only if you have no uncommitted rebuilt stores).

## Storyboard

| # | Time | Screen | What I say |
|---|---|---|---|
| 1 | 0:00-0:15 | README header with the bug picture (`docs/bug_graph.png`) | "AVA compares a RISC-V core against Spike and writes a bug report per run. After a week that is a pile of JSON. I turned it into a graph in Relate. This is one bug: its instruction, the issue that tracks it, the PR that closed it, and the nights it showed up. It was closed after night 5 and came back on night 10." |
| 2 | 0:15-0:35 | `avag brief` on the campaign store, scrolling: new in the latest run, closed but still failing, came back, no issue | "One command gives me the morning page: what is new, which closed issues still fail, which bugs came back, which have no issue. Every line is a named question over the graph." |
| 3 | 0:35-0:50 | `ask returned`, `show 144eab`, then `ask variants` | "Here is the bug that came back, with every occurrence and how to reproduce it. A second node under each signature separates two faults that share an instruction." |
| 4 | 0:50-1:05 | `--store store/ava.rl ask blindspots`, then `ask issues` | "The real Ibex runs have no mismatches, so I say that plainly. What the graph shows is what was never compared: CSRs, privilege and traps. AVA's own 287 commits, 76 issues and 124 PRs are in the same store." |
| 5 | 1:05-1:30 | Claude Code in the repo, `ava-graph` tools loaded. Prompt: *"Which bugs have no issue? Link the worst one to HUNT-001/ava-relate-graph#1."* | "The questions are also an MCP server, so a coding agent can ask them. Its Cypher access is read-only, so the link is the only thing it can write." |
| 6 | 1:30-1:55 | README "What I measured": the join-question table, then `store/ava.rl` in the file tree and the repo URL | "I measured it. On questions that join runs, issues and PRs with an 8-turn cap, an agent with only files finished 8 of 18. With the graph it finished 17. With SQLite, 18. So what helps is a queryable store, and I report that plainly. Everything lives in one Relate file, committed next to the data." |

## Checklist

- Under 2:00, and no screen shows a token, a path under `C:\Users`, or a notification
- Scene 4 says plainly that the real runs have no mismatches; the campaign's bugs are injected faults, and scene 3 is on that data
- Upload as unlisted on YouTube and paste the link into Devpost and the README
