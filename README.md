# ava-relate-graph

**A Relate graph of RISC-V verification runs that lets a coding agent ask "is this the same bug?" instead of re-reading JSON.**

[AVA](https://github.com/HUNT-001/ai-chip-design-platform), my RISC-V verification platform, compares an RTL core against the Spike ISS one instruction at a time and writes a `bug_report.json` per run. After a week of nightly runs that is hundreds of reports, and the questions that matter cut across all of them:

- Is this the same bug I saw on Monday, or a new one?
- Which bugs have no issue yet? Which issues are closed while their bug still fires?
- What did last night's run fix, and what did it break?
- Which instructions has no run ever executed, and which fields has no run ever compared?

None of that is answerable from one report. All of it is a short query once runs, reports, bugs, instructions, issues, PRs and commits are nodes in one graph. This project builds that graph in [Relate](https://relatedb.ai/) (the hackathon theme, "Context, Connected") and gives it to people through a CLI and to coding agents through an MCP server.

## Use case

The problem: verifying a RISC-V core produces thousands of nightly reports, and the questions that matter (same bug as Monday? closed issue still failing? what else does this fix touch?) cross all of them. The relationships that matter: run to report to mismatch, mismatch to a root-cause signature, signature to its instruction, issue, PR and commits, and each RTL module to the modules it instantiates.

In plain words:

A computer chip is designed in code long before anyone builds it, and a mistake found after manufacturing costs millions. So the design is tested first. For a RISC-V processor the test is easy to describe: run the same program on the design and on a trusted reference simulator, one instruction at a time, and stop at the first step where their answers differ. Picture two calculators given the same key presses, and a referee who writes down the first button where they disagree. [AVA](https://github.com/HUNT-001/ai-chip-design-platform) is that referee, and each run leaves a bug report.

Run it every night and the reports pile up. Finding a mismatch stops being the hard part; remembering what it means is. Have we seen this before? Does it have a ticket? Did yesterday's fix work, or did it break something else? **This repo is the memory.** Every run, bug, instruction, ticket, fix and commit is a node in one Relate graph, so those questions are one short query, for a person at a terminal or for a coding agent.

![12 nights of nightly runs as a 3D grid: one row per bug, one column per night, height is how many mismatches. Grey bars have an issue, orange bars have none, red bars are still failing after their issue was closed.](docs/graph_3d.gif)

The same campaign as the graph holds it: one row per bug, one column per night. The orange rows are bugs nobody has filed an issue for; the red bars are bugs that came back after someone closed their ticket. `python scripts/draw_3d.py` redraws it from the store.

## Why it is worth a look

- **It answers what it should.** On 11 faults I injected into real Ibex traces, five of its questions (new, fixed, untracked, closed-but-failing, came back) match my injection record with precision and recall 1.00. [Details](#what-i-measured)
- **It runs anywhere in a minute.** No server, no API key, no network. The graph is one committed file, there are 38 tests, and CI builds the store and posts a morning brief on every push.
- **It scopes a fix.** The graph also holds Ibex's module tree. `avag blast mulh` says which of the 10 bugs sit under the same parent block as the `mulh` bug and need a re-check, and which 4 do not. [Details](#blast-radius-what-else-a-fix-can-touch)
- **It is built for agents.** An MCP server gives Claude Code the graph: read-only Cypher, plus one writer that links a bug to an issue and refuses ambiguous input. Within an 8-turn budget, on six multi-hop questions the agent finished 17 of 18 with the graph and 8 of 18 from the raw files; the misses ran out of turns, none were wrong answers.
- **It says what is and is not proven.** A SQLite copy of the same facts scored 18 of 18 too, so the gain comes from giving the agent connected, queryable context, not from the graph model alone. The README reports that, along with the other limits I hit.
- **It is honest about the data.** Real Ibex runs came out clean, so the bugs are injected faults, labelled as such. The link to issues, PRs and commits comes from AVA's real GitHub history.

![One bug as the graph holds it: its instruction, corruption pattern, issue, the PR that closed it, and the nights it was reported](docs/bug_graph.png)

One bug as the graph holds it: its instruction, its corruption pattern, the issue that tracks it, the PR that closed that issue, and the nights it was reported. The dashed line is the night the issue was closed; the bug came back on night 10. `python scripts/draw_bug.py --sig 144eab` redraws it from the store.

## Try it in 60 seconds

No server, no API key, no network. The graph is a committed file.

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1      # Linux/macOS: . .venv/bin/activate
pip install -e ".[dev]"
avag --store store/campaign.rl brief                     # one page: what changed, what is broken, what is untracked
avag --store store/campaign.rl ask unverified            # closed issues whose bug still fires
```

## How it uses Relate

- **Mode:** single file
- **Why this mode:** each store is one portable `.rl` file that travels with its data and opens with no server, so judges and CI can inspect it directly; the MCP server opens it per call, and writes are idempotent `MERGE`s
- **What the graph models:** Run, Report, Mismatch, Signature, Instruction, Fingerprint, Issue, PR, Commit and Module nodes, joined so that one bug links its runs to its issue, its fix and its place in the module tree (see [What the graph models](#what-the-graph-models))

More detail on how and why:

| | |
|---|---|
| **Mode** | Single file: `store/ava.rl` (real and synthetic runs, AVA's issue history) and `store/campaign.rl` (the 384-run campaign). Both are committed. |
| **Why that mode** | The graph belongs next to the runs it describes. One file can be committed, attached to a CI artefact or copied to another machine, and it opens with no server. The MCP server opens it per call, so a coding agent needs no setup beyond one line of config. |
| **Where the data lives** | `store/*.rl`, rebuilt from the committed inputs in `fixtures/` (see Reproduce). Report paths in the stores are relative, never absolute, and a test checks that. |
| **Query language** | Cypher, through the `relate-db` 1.5 Python client |
| **Writes** | Every write is a `MERGE` on a natural key under uniqueness constraints, so re-ingesting changes nothing |
| **Why a graph and not SQL** | On the fixed-depth joins I measured, SQLite did as well (experiment 6). I chose Relate because the domain is a web of links (run, report, bug, instruction, issue, PR, commit), the edges name those links, and Relate is embedded in one file like SQLite. I have not shown the graph winning on any question. The module tree behind `avag blast` is the variable-depth case; SQLite answers it too, with recursive CTEs, and a test checks that both return the same rows; an agent did equally well with either (experiment 7). |
| **Relate features used** | Uniqueness constraints on every node key; parameterised Cypher throughout; `UNWIND` for bulk coverage writes; `OPTIONAL MATCH`, list comprehensions and `reduce` for the time-based questions (`returned`, `unverified`); `read_only=True` for the agent's Cypher tool, so the engine itself refuses writes and leaves the file's bytes unchanged. |
| **Limits I hit** | A store allows one open at a time, even read-only while a writer holds it, so the MCP server opens it per call and CLI use during a call can fail with `storage locked`. Opening a store for writing rewrites its bytes, which makes git show it modified; the eval works on copies and `git checkout store/` restores it. |
| **Not used** | Vector search, and Relate's own agent skill and MCP endpoint (listed on relatedb.ai). Per Relate's docs, its MCP endpoint (`relate serve --mcp stdio --database X --read-only`) exposes `read_cypher` and `get_schema` (plus `write_cypher` when writable), and its skill is a CLI/Cypher cheat sheet. I wrote a small MCP server instead so the agent also gets named domain questions (`blast_radius`, the brief). I did measure the two against each other (experiment 7): both answered 18/18, and Relate's endpoint took a median of 5 turns against 4 for mine, so mine is a modest convenience, not a requirement. I did not test the skill. |

## What the graph models

```
(:Run)-[:HAS_REPORT]->(:Report)-[:FOUND]->(:Mismatch)-[:INSTANCE_OF]->(:Signature)-[:ON]->(:Instruction)
(:Report)-[:COMPARED {side}]->(:Log {sha256})        (:Report)-[:NOT_COMPARED {side}]->(:Field)
(:Mismatch)-[:AT]->(:PC)                             (:Run)-[:EXECUTED {count}]->(:Instruction)
(:Signature)-[:TRACKED_BY]->(:Issue)                 (:PR)-[:CLOSES]->(:Issue)
(:Commit)-[:REFERENCES]->(:Issue|:PR)                (:Commit)-[:MERGES]->(:PR)
(:Run)-[:AT_COMMIT]->(:Commit)
(:Module)-[:INSTANTIATES]->(:Module)               (:Instruction)-[:IMPLEMENTED_IN]->(:Module)
(:Mismatch)-[:HAS_FINGERPRINT]->(:Fingerprint {mask})-[:REFINES]->(:Signature)
```

A **Signature** is the root-cause key: `sha256("type|field|mnemonic")[:12]`, so the same kind of divergence on the same field of the same instruction is one bug wherever and whenever it shows. Ninety-two campaign runs that report a `mul` write-back mismatch are 92 `Run` nodes and one `Signature`. That one edge turns a list into a history, and it joins the runs to the issue that tracks the bug and the PR that closed it. The reference ISA (RV32IM) is seeded as `Instruction` nodes, so "never executed" is a missing `EXECUTED` edge, and "never compared" is a `NOT_COMPARED` edge from a report to a `Field`.

## The morning brief

`avag --store store/campaign.rl brief` prints one page of markdown: what is new in the latest run, what disappeared, which closed issues still fail, which bugs came back after a close, which recurring bugs have no issue, and which fields were never compared. Every line is a named question, so each can be asked again on its own. CI writes it to the job summary. `--out brief.md` saves it.

## Blast radius: what else a fix can touch

After a fix, which other bugs should I re-run? The graph holds Ibex's module tree (read from [lowRISC/ibex](https://github.com/lowRISC/ibex) at commit `3be5223`: 30 modules, 34 instantiations, up to four levels, `ibex_top_tracing > ibex_top > ibex_core > ibex_ex_block > ibex_alu`) and links each instruction to the block that executes it. That link is my annotation of Ibex's datapath (the ALU also does branch compares and jump adds), kept in `src/avagraph/rtl.py`, not something the parser extracts.

```
$ avag --store store/campaign.rl blast mulh
# a change to bug 144eab (mulh), in ibex_multdiv_fast reaches, going up: ibex_ex_block (1) > ibex_core (2) > ...
# bugs to re-check (up 1 level): 6
signature     instr  module             hops  status
144eab4d956a  mulh   ibex_multdiv_fast  0     returned after its issue closed
79b5b23b1372  divu   ibex_multdiv_fast  0     tracked
d31618c58a41  mul    ibex_multdiv_fast  0     tracked
23fe01bec0d6  addi   ibex_alu           2     no issue
865851cdf3b3  sra    ibex_alu           2     no issue
e9baf8d22d71  add    ibex_alu           2     tracked
```

The set is every bug located under a parent of the changed module (`--up N` goes N levels higher), nearest first. A `mulh` fix lives in the multiplier block; its parent `ibex_ex_block` also holds the ALU, so the ALU's bugs are in scope, and the 4 bugs in the load-store unit and the CSR file are not. `hops` is the number of levels up to the shared parent plus the levels back down, and `status` joins in the issue state. `avag blast ibex_ex_block`, a signature prefix or an instruction all work, and the MCP server exposes it as `blast_radius`.

```cypher
MATCH p1=(a:Module)-[:INSTANTIATES*0..1]->(m:Module {name: $m})
MATCH p2=(a)-[:INSTANTIATES*0..8]->(c:Module)
MATCH (c)<-[:IMPLEMENTED_IN]-(:Instruction)<-[:ON]-(s:Signature)
RETURN s.id, c.name, a.name, length(p1) + length(p2) AS hops
```

Two limits. This is structural, from the instantiation tree, not signal-level data flow, so it over-approximates. And SQLite returns the same rows: `sqlbase.blast_sql` does it with two recursive CTEs and a test compares both on five cases. The graph version is shorter to write; experiment 7 has an agent answer six such questions with each store.

## In AVA's nightly

`avag check --fail-on returned,unverified` exits 1 when a bug came back after its issue was closed, or a closed issue's bug still fails, and prints which. `examples/ava-nightly.yml` is a workflow for AVA's repo that downloads the nightly run folders, keeps one graph between nights in the Actions cache, loads the issue and PR history, posts the brief to the job summary, and then runs that check, so a re-opened bug turns the night red. An issue is linked to a bug when it quotes the bug's 12-hex signature. I do not modify AVA, so I have not run this workflow inside it: the file parses, and every command in it is exercised by this repo's tests and CI.

## Questions

`avag questions` lists them; `avag ask <name>` runs one.

| Name | Asks |
|---|---|
| `clusters` | Which mismatches are the same bug? |
| `variants` | Which signatures hide more than one corruption pattern? |
| `untracked` | Which recurring bugs have no issue yet? |
| `regressions` / `fixed` | Which bugs appeared in, or disappeared from, the latest run? |
| `returned` | Which bugs came back after their issue was closed, after a gap? |
| `intermittent` | Which bugs vanished for a run date and came back, fixed or not? |
| `unverified` | Which issues are closed while their bug still shows up in the latest run? |
| `hotspots` | Which instructions break most relative to how often they run? |
| `untested` | Which reference instructions has no run executed? |
| `blindspots` | Which fields has no run compared, because one side never reported them? |
| `issues` | Which issues drew the most commits, and which PRs closed them? |

Also `avag show <signature-prefix>`, `avag link <signature> <issue>`, `avag cypher "<query>"`.

## Setup and run

Prerequisites: Python 3.10+ and git. No API key and no server.

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1      # Linux/macOS: . .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q                                      # 38 tests

avag --store store/ava.rl ask clusters                   # the committed store opens as is
avag --store store/ava.rl ask blindspots
avag --store store/campaign.rl ask unverified
```

First result: `avag --store store/campaign.rl brief` prints the one-page morning brief, and `avag --store store/campaign.rl blast mulh` lists the bugs to re-check after a fix.

## Where the data lives

The persistent Relate stores are committed in this repo: `store/campaign.rl` (the 384-run campaign) and `store/ava.rl` (real Ibex vs Spike runs and AVA's GitHub history). They are rebuilt from the inputs in `fixtures/` (see Reproduce).

Opening a store rewrites a few bytes, so git may show it as modified; `git checkout store/` resets it (not while you have uncommitted rebuilt stores).

## For coding agents (MCP)

`.mcp.json` registers the stdio server (`python -m avagraph.mcp_server`), so Claude Code in this folder picks it up after you approve it. It exposes `ask` (the named questions), `show_signature`, `cypher` (opened with Relate's `read_only=True`, so it cannot write, and it carries the schema in its description) `blast_radius` (the modules above a change and the bugs to re-check) and `link_issue`, the only tool that writes. Any MCP client can run `avag-mcp --store store/ava.rl`.

## What I measured

Six experiments, all reproducible from this repo. They test whether connected context helps an agent and where it does not; the results are mixed, and I report them as they came out.

**1. The graph's answers match what I injected.** I injected 11 known faults into real Ibex traces over 12 simulated nights (384 runs, every run compared by AVA's own comparator). Expected answers come from my injection record, never from the graph.

| Question | Precision | Recall |
|---|---|---|
| `regressions`, `fixed`, `untracked`, `unverified`, `returned` | 1.00 | 1.00 |

`returned` first scored 0.33: a bug that merely vanished for a night looks like one that came back, so it over-reported. It now asks for evidence of a fix, a bug seen again after its issue was closed, with at least one run date in between, and scores 1.00 (one true return in 11 faults, so read that as "no false positives here", not as proof). The looser question is kept as `intermittent` and still flags a flaky `addi`.

The signature (below) merges two different `mul` faults into one bug (pair precision 0.87, recall 1.00) and blames a wrong branch target on the `add` that follows the `bne`. Those are limits of "type + field + instruction" as a bug identity.

I kept the signature unchanged and added a `Fingerprint` under it: the bits that differ between the RTL and ISS values (`rtl XOR iss`). Read back from the graph, signature plus fingerprint scores pair precision 1.00, recall 1.00, and `variants` lists the signature that hides two patterns (`0x1` and `0xffff0000`). Two cautions: I chose the fingerprint after seeing which pair merged, and it only works for faults that flip a fixed set of bits. A bug whose wrong value depends on its operands would split into many fingerprints, so treat it as a second opinion, not as the bug identity. `results/graph_vs_truth.json`

**2. Scale.** The same question ("which mismatches are the same bug?") against the graph and against a plain scan of the JSON files, with the same parser. Both give identical answers at every size.

| Runs | Ingest | Store | Graph | JSON scan | What a reader takes in (scan / graph) |
|---|---|---|---|---|---|
| 48 | 1.8 s | 0.3 MB | 24 ms | 5 ms | 336 KB / 1.6 KB |
| 384 | 9.7 s | 2.3 MB | 27 ms | 44 ms | 2.7 MB / 6.7 KB |
| 960 | 21 s | 5.8 MB | 42 ms | 105 ms | 6.9 MB / 15 KB |

Speed is not the story: opening the store costs about 20 ms, so a scan wins below roughly 200 runs. The story is the last column. `results/scale_clusters.png`

**3. Does it help an agent?** The same 10 triage questions about the 384-run campaign, put to Claude Code (`claude -p`, headless) three ways, 3 repeats each, 90 runs in total. Every setup gets the same raw files and a shell; the graph setups also get the MCP server.

| Setup | Correct | Turns (median) | Time (median) | Input tokens (median) | Reported cost, 30 runs |
|---|---|---|---|---|---|
| Files only | 30/30 | 9 | 37 s | 333k | $3.73 |
| Graph, raw Cypher | 30/30 | 3 | 11 s | 119k | $1.67 |
| Graph, named questions | 30/30 | 3.5 | 13 s | 132k | $2.45 |

What this shows: **accuracy was 100% everywhere, so the graph did not make the agent more correct at this scale.** A capable agent with a shell writes a script over 384 small JSON files and gets the right answer. What the graph changes is the cost of getting there: about a third of the turns and tokens, and about a third of the time. The gain is on questions that aggregate across runs, nights and issues (`regressions` 9 turns to 3 or 4, `fixed` 10 to 3, `came_back` 10 to 3 or 4). On single lookups (`mul_runs`, `csr_hits`) all three setups take 3 turns.

What it does not show: **the named questions did not beat raw Cypher.** Once the Cypher tool's description carried the graph schema, plain Cypher was as good or slightly better. The named-question setup cost more mainly because of one question, `verified`, that has no named question: in 2 of 3 repeats those agents took 23 turns, wandering between Cypher and file tools before answering correctly. Caveats: one agent, 3 repeats, small data, and I tuned the tool descriptions after a 9-run pilot (`results/pilot_v1.jsonl`, kept) that used `regressions`, `unverified` and `mul_runs`, so those three are not a clean test. At 960 runs a files-only agent has 6.9 MB to get through, and I have not run the agent eval there. `results/agent_eval.png`, `results/agent_runs.jsonl`

**4. Does it help when the question needs a join?** Six multi-hop questions, each joining runs, bugs, issues and pull requests (for example, which merged PRs closed an issue whose bug still appears in the last night), with the agent capped at 8 turns. Same setups, 3 repeats, 54 runs, model `claude-sonnet-5`.

| Setup | Correct | Turns (median) | Time (median) | Input tokens (median) | Reported cost, 18 runs |
|---|---|---|---|---|---|
| Files only | 8/18 (44%) | 9 | 39 s | 328k | $2.23 |
| Graph, raw Cypher | 15/18 (83%) | 5 | 21 s | 210k | $1.69 |
| Graph, named questions | 17/18 (94%) | 5.5 | 22 s | 226k | $1.52 |

Here a queryable store makes the agent more reliable, with one precise meaning: **it finishes inside the turn budget.** (Experiment 6 shows that this is true of SQLite too.) All 14 wrong results were runs that ran out of turns without giving an answer; no setup returned a wrong answer. Files-only against the named-question setup is 8/18 against 17/18 (Fisher exact p = 0.003); against raw Cypher it is p = 0.04. The cap is my choice, and the first experiment, with 30 turns and single-hop questions, had no failures in any setup, so the claim is about budgeted agents and joins, not about correctness in general. One question, `late_runs`, defeated every setup at least once.

**5. Does it still help on data I did not generate?** Six questions about AVA's own GitHub history (76 issues, 124 PRs, 287 commits). The links come from GitHub itself, and the answers are plain Python over the raw snapshot, so nothing here depends on my fault injector. Same setups, 3 repeats, 8-turn cap, 54 runs.

| Setup | Correct | Turns (median) | Reported cost, 18 runs |
|---|---|---|---|
| Files only | 14/18 (78%) | 5 | $1.66 |
| Graph, raw Cypher | 12/18 (67%) | 6 | $1.86 |
| Graph, named questions | 15/18 (83%) | 4.5 | $1.81 |

**No setup is better here**: none of the differences is significant (p ≥ 0.4). Two files of 200 items and 287 commits are small enough to read with a script, and the agents in the graph setups did not call the graph tools in 10 of 18 runs. Three of the 13 misses were format errors: the agent listed the matching items when the question asked for a count (correct sets, wrong answer line). I kept the strict scoring. The graph's advantage in experiments 3 and 4 comes from joining many runs, issues and PRs, and it disappears when the data is small. Both findings are in the results folder.

**6. Is it the graph, or just having a database?** The same hard questions, the same 8-turn cap, with the same facts loaded into SQLite (one table per node kind, join tables for relationships, indexes) and one read-only SQL tool in place of Cypher. 18 more runs.

| Setup (hard questions, 18 runs each) | Correct | Turns (median) | Input tokens (median) | Reported cost |
|---|---|---|---|---|
| Files only | 8/18 (44%) | 9 | 328k | $2.23 |
| Graph, raw Cypher | 15/18 (83%) | 5 | 210k | $1.69 |
| Graph, named questions | 17/18 (94%) | 5.5 | 226k | $1.52 |
| **SQLite, raw SQL** | **18/18 (100%)** | **4.5** | **161k** | **$1.40** |

**SQLite did as well as the graph here.** SQLite against files-only is p = 0.0003; SQLite against the named-question graph is p = 1.0, so the two are not distinguishable at this sample size. What helps the agent on these questions is a structured store with a query tool and a schema it can read, not the graph model. These questions are fixed-depth joins, which SQL handles well, and I designed both schemas after writing the questions, so neither store was tested blind. I have not found a question where the graph wins. The case where I would expect it to is variable-depth traversal, which experiment 7 tests on the module tree. What the graph gives here is a model whose edges read like the domain (`TRACKED_BY`, `CLOSES`, `REFINES`), one file with no server, and the same fit for the agent as a database. `results/agent_eval_hard.json`

**7. A variable-depth question: the module tree.** Six questions that join the Ibex module tree to the bug data, for example which bugs sit under `ibex_ex_block` at any depth, which modules instantiate `ibex_alu` directly or indirectly (four levels), and how many tree steps separate two bugs. Expected answers come from the hierarchy file and plain Python, and a test checks them against the graph. Same cap and model, 3 repeats, 54 runs; the files setup gets the hierarchy as JSON.

| Setup | Correct | Turns (median) | Time (median) | Input tokens (median) | Reported cost, 18 runs |
|---|---|---|---|---|---|
| Files only | 12/18 (67%) | 9 | 33 s | 327k | $2.22 |
| Graph, named questions | 18/18 (100%) | 4 | 17 s | 163k | $1.16 |
| SQLite, raw SQL | 18/18 (100%) | 4 | 17 s | 160k | $1.16 |
| Relate's own MCP endpoint | 18/18 (100%) | 5 | 17 s | 210k | $1.76 |

**The graph and SQLite tied again, and so did Relate's own endpoint.** I added a fourth setup after the first three: the same store served by Relate 1.6.0's `relate serve --mcp stdio --read-only`, whose tools are `read_cypher` and `get_schema`, with the same prompt and 8-turn budget. It answered all 18 correctly, using a median of 5 turns and 210k input tokens against 4 and 163k for my server. That is a difference in effort, not accuracy, at n = 18 and untested for significance; my server's named tools and schema notes may be what saves the turn. Relate's endpoint needs no code from me, and on these questions it is as accurate. Files only against the graph is 12/18 against 18/18 (Fisher exact p = 0.019); the graph against SQLite is p = 1.0. All 6 files-only misses ran out of turns without an answer, and no setup gave a wrong answer. The agent wrote its own recursive CTEs for SQLite without trouble, so on this tree I found no question where the graph model beats SQLite. What I can say is narrower: a queryable store with the hierarchy and the bugs in one place halves the turns and the cost against raw files, and the graph says it in fewer lines of query. The tree is small (30 modules, four levels), the instruction-to-block map is my annotation, and the model and repeats are few.

## Reproduce

Needs a checkout of AVA next to this repo (read only, I never modify it). Recorded against AVA commit `7488ff8`.

```powershell
python scripts/import_ibex.py --ava ..\ai-chip-design-platform --out fixtures/ibex   # real Ibex vs Spike: convert, cut, compare
python scripts/export_github.py --ava ..\ai-chip-design-platform --out fixtures/github   # issues, PRs, #NNN references
python scripts/campaign.py --ava ..\ai-chip-design-platform                          # 384 runs + truth.json (truth.json is deterministic)
git clone --depth 1 https://github.com/lowRISC/ibex <scratch>\ibex; python scripts/export_rtl.py <scratch>\ibex   # fixtures/rtl/ibex_hierarchy.json

avag --store store/ava.rl ingest fixtures/reports
avag --store store/ava.rl ingest fixtures/ibex
avag --store store/ava.rl github fixtures/github
avag --store store/ava.rl rtl fixtures/rtl                                          # module tree; same for store/campaign.rl

tar -xzf fixtures/campaign/runs.tar.gz -C <scratch>                                 # then, from <scratch>:
avag --store <repo>/store/campaign.rl ingest runs
avag --store <repo>/store/campaign.rl github <repo>/fixtures/campaign/github

python scripts/score_graph.py --store store/campaign.rl                              # experiment 1
python scripts/draw_bug.py --store store/campaign.rl --sig 144eab                    # the one-bug picture (needs matplotlib)
python scripts/draw_3d.py                                                              # the rotating 3D grid, docs/graph_3d.gif
python scripts/campaign.py --ava ..\ai-chip-design-platform --out big --configs 20   # 960 runs
python scripts/bench_scale.py --runs big/runs                                        # experiment 2
pip install -e ".[eval]"; python scripts/agent_eval.py prepare; python scripts/agent_eval.py run --repeat 3; python scripts/agent_eval.py report   # experiment 3, needs Claude Code
python scripts/agent_eval.py run --set hard --repeat 3 --max-turns 8; python scripts/agent_eval.py report --set hard   # experiment 4: six multi-hop questions
python scripts/agent_eval.py prepare --set hard; python scripts/agent_eval.py run --set hard --conditions sql --repeat 3 --max-turns 8; python scripts/agent_eval.py report --set hard   # experiment 6: the same questions against SQLite
python scripts/agent_eval.py prepare --set blast; python scripts/agent_eval.py run --set blast --conditions files,graph,sql,relate --repeat 3 --max-turns 8; python scripts/agent_eval.py report --set blast   # experiment 7: the module tree
python scripts/agent_eval.py prepare --set real; python scripts/agent_eval.py run --set real --repeat 3 --max-turns 8; python scripts/agent_eval.py report --set real   # experiment 5: AVA's own GitHub history
```

## The data, and what is real

- **`fixtures/ibex/`**: four real Ibex vs Spike runs from AVA's `validation/ibex` (arith_branch, csr, loadstore, muldiv), converted and compared with AVA's own tools. **They contain no mismatches.** What they give the graph is coverage and `blindspots`: Ibex's tracer reports no CSRs, privilege mode or traps, so no real run has ever compared those.
- **`fixtures/reports/`**: three small synthetic runs built from AVA's sample logs, which supply the bug clusters in the CLI examples.
- **`fixtures/campaign/`**: fault injection on the real Ibex traces. The faults are mine, not RTL bugs, and each run goes through AVA's comparator unchanged. `truth.json` records what was injected; the issue and PR snapshot there is synthetic.
- **`fixtures/rtl/`**: the module names and instantiation pairs of Ibex's RTL (`scripts/export_rtl.py` parses a checkout of lowRISC/ibex; only names are committed, no RTL text). Instances inside `generate` blocks count even when a parameter turns them off.
- **`fixtures/github/`**: AVA's real issue history (287 commits, 76 issues, 124 PRs as of Dec 4). No AVA issue names a signature yet, so `unverified` is empty on the real history and the graph links issues to bugs only when an issue's text contains the exact signature.

## Related work, and what I did not compare

I did not benchmark against any of these. I read their public pages to place this project, and I only state what those pages say.

| Area | What exists | How this differs |
|---|---|---|
| Commercial regression triage | [Cadence Verisium AutoTriage](https://community.cadence.com/cadence_blogs_8/b/fv/posts/automate-regression-failure-triage-with-the-cadence-verisium) (its blog says grouping failures by description cannot tell whether they come from the same bug); [Synopsys Verdi RDA](https://synopsys.com/blogs/chip-design/ml-regression-failure-analysis.html) (ML binning of regression failures, [clustering by simulation-log similarity](https://dvcon-proceedings.org/wp-content/uploads/Paper-2.2-Tutorial-Debug-Automation-with-AI.pdf)); [Siemens Questa Regression Navigator](https://eda.sw.siemens.com/en-US/ic/questa-one/verification-iq/regression-navigator) (rule-based failure triage plus ML) | They work on full-design simulation logs inside closed suites. This works on AVA's RTL-vs-ISS comparator reports, is open, runs from one committed file, and links bugs to issues, PRs and commits so an agent can ask across them. I have not used these tools and make no claim about how they perform. |
| Crash deduplication in fuzzing | Signatures from stack hashes. A [ClusterFuzz issue](https://github-redirect.dependabot.com/google/oss-fuzz/issues/8389) describes its heuristic of the top three stack frames, and says it can group two different bugs together. | The same idea, applied to RTL-vs-ISS mismatches: a signature from type, field and instruction. It over-merges in the same way (my two `mul` faults), which the fingerprint addresses. |
| Agent memory graphs | [Graphiti / Zep](https://github.com/getzep/graphiti): temporal context graphs for agents, built autonomously from unstructured and structured data, with an MCP server. | Graphiti extracts a graph from text. Here the graph comes from a deterministic ingest of structured reports, so there is no LLM in the loop that builds it. I did not compare retrieval quality. |
| Embedded graph databases | Kuzu was [abandoned by its sponsor in October 2025](https://www.theregister.com/2025/10/14/kuzudb_abandoned/); [RyuGraph](https://github.com/predictable-labs/ryugraph) continues it as a fork. | Relate is the embedded option chosen here. Beyond Relate, the only store I compared against is SQLite (experiment 6). |

## What I built, and what I used

I built the graph model, ingest, queries, CLI, MCP server, import and campaign scripts, scorer, benchmark and eval harness in this repo. I used AVA (my own project, read only) for the reports and the comparator, `relate-db` for the store, Claude Code as the agent under test, and `matplotlib` for the charts. The module tree comes from the lowRISC/ibex RTL (Apache-2.0), read once; the instruction-to-block map is my own annotation.

## Layout

```
src/avagraph/    isa.py decoder, model.py report parsing, store.py schema and ingest, queries.py, rtl.py (module tree, blast radius), brief.py, cli.py, mcp_server.py
scripts/         import_ibex, export_github, campaign, score_graph, bench_scale, agent_eval, export_rtl, draw_bug, draw_3d, demo.ps1
examples/        ava-nightly.yml (a workflow to paste into AVA's repo)
fixtures/        ibex/ reports/ github/ campaign/ rtl/
store/           ava.rl, campaign.rl
results/         charts and the raw numbers behind every table above
video/           the demo video's source (canvas scenes, render.py; the mp4 is not committed)
docs/            DEMO.md (demo script and storyboard), bug_graph.png, graph_3d.gif
```

## License

MIT
