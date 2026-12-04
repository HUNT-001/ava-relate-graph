# ava-relate-graph

**Turns a pile of RISC-V verification bug reports into a graph you can question.**

[AVA](https://github.com/HUNT-001/ai-chip-design-platform) compares an RTL core against the Spike ISS instruction by instruction and writes one `bug_report.json` per comparison. After a week of nightly runs that is dozens of reports, and the questions that matter cut across all of them:

- Is this the same bug I saw on Monday, or a new one?
- Which bugs have no issue filed yet?
- What did last night's run fix, and what did it break?
- Which instructions has no test ever executed?

None of those is answerable from one report. All of them are short graph queries once the reports, the instructions, the runs and the issues are nodes. `ava-relate-graph` builds that graph in [Relate](https://relatedb.ai/) and ships the questions as one-word commands.

## How I use Relate, and why

| | |
|---|---|
| **Mode** | Single file: `store/ava.rl` |
| **Why that mode** | The graph belongs next to the runs it describes. One file can be committed, attached to a CI artefact or copied to another machine, and it opens with no server. Judges can inspect it directly. |
| **Where the data lives** | `store/ava.rl` (committed). Sources are AVA's own artefacts under `fixtures/reports/<run_id>/`: `bug_report*.json` and the ISS commit log. |
| **Query language** | Cypher, through the `relate-db` Python client |
| **Writes** | Every write is a `MERGE` on a natural key, guarded by uniqueness constraints, so re-ingesting a run changes nothing |

### What the graph models

```
(:Run)-[:HAS_REPORT]->(:Report)-[:FOUND]->(:Mismatch)-[:INSTANCE_OF]->(:Signature)-[:ON]->(:Instruction)
(:Report)-[:COMPARED {side}]->(:Log {sha256})
(:Mismatch)-[:AT]->(:PC)
(:Run)-[:EXECUTED {count}]->(:Instruction)
(:Signature)-[:TRACKED_BY]->(:Issue)
```

A **Signature** is the root-cause key: the same kind of divergence (`REGMISMATCH`, `MEMMISMATCH`, …) on the same field of the same instruction. Three runs that each report `x10 write-back mismatch` on `mul` are three `Mismatch` nodes and one `Signature`. That one edge is what turns a list into a history.

The reference ISA (RV32IM by default) is seeded as `Instruction` nodes, so "never executed" is a question about a missing `EXECUTED` edge rather than something I have to compute by hand.

## Run it

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

avag ingest fixtures/reports      # builds store/ava.rl
avag ask clusters                 # same bug across runs
avag ask untracked                # recurring bugs with no issue
avag ask regressions              # new in the latest run
avag ask fixed                    # gone from the latest run
avag ask hotspots                 # failures vs how often the instruction ran
avag ask untested                 # reference instructions never executed
avag show d31618                  # every occurrence of one bug, with repro commands
avag link d31618 HUNT-001/ai-chip-design-platform#191 --title "mul write-back"
avag cypher "MATCH (s:Signature)<-[:INSTANCE_OF]-(m) RETURN s.mnemonic, count(m)"
```

Point it at a real AVA checkout with `avag ingest ../ai-chip-design-platform/sim_runs`. Each directory holding `bug_report*.json` is one run, named as AVA names it.

Sample output on the bundled fixtures (three nightly runs):

```
signature     type          field     instr  hits  runs  run_ids
d31618c58a41  REGMISMATCH   rd_val    mul    3     3     run-2026-12-03,run-2026-12-02,run-2026-12-01
596433ed2071  MEMMISMATCH   mem_addr  sw     1     1     run-2026-12-01
d48cefbb49f0  TRAPMISMATCH  trap      addi   1     1     run-2026-12-02
```

## Tests

```bash
pytest -q
```

They cover the RV32IM decoder, report parsing, clustering across runs, idempotent ingest, the fixed/regression views, coverage gaps, issue linking and the CLI writing a persistent store.

## Layout

```
src/avagraph/isa.py       RV32IM reference set and decoder (used when a record has no disasm)
src/avagraph/model.py     reads bug_report.json and commit logs; no database code
src/avagraph/store.py     schema, MERGE-based ingest, issue links
src/avagraph/queries.py   the named questions, in Cypher
src/avagraph/cli.py       avag
fixtures/reports/         AVA comparator output for three runs
store/ava.rl              the Relate store built from them
```

## Roadmap to the Dec 11 submission

- [x] Graph model, idempotent ingest, six questions, CLI, tests
- [ ] Ingest real Ibex vs Spike runs from AVA's `validation/ibex`
- [ ] Import GitHub issues and PRs (`#NNN` references in commit messages) as `Issue` and `PR` nodes
- [ ] Expose the questions over MCP so a coding agent can ask the graph before it files a bug
- [ ] 1–2 minute demo video

## License

MIT
