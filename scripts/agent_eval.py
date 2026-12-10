"""Does connected context make a coding agent more reliable? Measure it.

  python scripts/agent_eval.py prepare                  # work folders under %TEMP%/ava-eval
  python scripts/agent_eval.py run --repeat 3           # resumable; appends results/agent_runs.jsonl
  python scripts/agent_eval.py report                   # results/agent_eval.json + chart
  (add --set hard to run/report/questions for the multi-hop question set)

The same questions about the 384-run fault campaign are put to Claude Code
(`claude -p`, headless) under three setups, each in its own folder holding the
same raw files (runs/, github/):

  files    file tools and Python only
  cypher   + the Relate store, through one MCP tool: read-only Cypher
  graph    + the ava-graph MCP server's named questions (and Cypher)

Expected answers come from fixtures/campaign/truth.json (what AGENT_D reported
for each injected fault), never from the graph. An answer is correct when its
set of values equals the expected set exactly.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from avagraph.model import signature  # noqa: E402

TRUTH = ROOT / "fixtures" / "campaign" / "truth.json"
WORK = Path(tempfile.gettempdir()) / "ava-eval"
OUT = ROOT / "results"
CONDITIONS = ["files", "cypher", "graph", "sql", "relate"]
DEFAULT_RUN = ["files", "cypher", "graph"]          # sql is the baseline; ask for it with --conditions
SERVER = {"cypher": "ava-graph", "graph": "ava-graph", "sql": "ava-sql", "relate": "relate"}
TOOLS = {
    "files": "Read,Grep,Glob,Write,Bash(python:*),Bash(python3:*)",
    "cypher": "Read,Grep,Glob,Write,Bash(python:*),Bash(python3:*),mcp__ava-graph__cypher",
    "graph": "Read,Grep,Glob,Write,Bash(python:*),Bash(python3:*),mcp__ava-graph",
    "sql": "Read,Grep,Glob,Write,Bash(python:*),Bash(python3:*),mcp__ava-sql__sql",
    "relate": "Read,Grep,Glob,Write,Bash(python:*),Bash(python3:*),mcp__relate",
}

PREAMBLE = """You are triaging a RISC-V verification campaign: 12 nights of runs comparing an RTL core with the Spike ISS.
This folder holds the raw data:
  runs/night-NN/<program>-cK/bug_report.json    AVA AGENT_D report; "mismatches" list, each with mismatch_type, differing_field, rtl_entry.disasm
  runs/night-NN/<program>-cK/run_manifest.json  run_id, night (1-12), started_at
  github/items.json, github/commits.json        the issue tracker: issues and PRs (state, closed_at, closes)
A bug is identified by its signature: the first 12 hex digits of sha256("<mismatch_type>|<differing_field>|<mnemonic>"),
where mnemonic is the first word of rtl_entry.disasm. An issue tracks the bug whose signature appears in its title.
{extra}
Answer the question. End your reply with exactly one line:
ANSWER: <comma-separated values>    (signatures as 12 hex digits, issues as plain numbers, counts as integers; ANSWER: none if empty)

Question: {q}"""
PREAMBLE_REAL = """You are looking at the GitHub history of a RISC-V verification project.
This folder holds the raw data:
  github/items.json    "items": issues and pull requests; each has number, kind ("issue" or "pr"), state, closed_at, merged_at (PRs), closes (issue numbers a PR closes)
  github/commits.json  "commits": each has sha, subject, refs (issue and PR numbers its message mentions), merges_pr (the PR number a merge commit merges, else null)
{extra}
Answer the question. End your reply with exactly one line:
ANSWER: <comma-separated values>    (issues and pull requests as plain numbers, counts as integers; ANSWER: none if empty)

Question: {q}"""
EXTRA = {
    "files": "",
    "cypher": "The same data is loaded in a Relate graph store; the ava-graph MCP server's cypher tool queries it "
              "(labels: Run, Report, Mismatch, Signature, Instruction, Issue, PR, Commit).",
    "graph": "The same data is loaded in a Relate graph store; use the ava-graph MCP server's tools.",
    "relate": "The same data is loaded in a Relate graph store, served by Relate's own MCP endpoint (tools read_cypher and "
              "get_schema). Labels: Run, Report, Mismatch, Signature, Instruction, Issue, PR, Commit.",
    "sql": "The same data is loaded in a SQLite database; the ava-sql MCP server's sql tool runs read-only SQL on it "
           "(tables: runs, mismatches, issues, prs, pr_closes, commits, commit_refs, commit_merges, signature_issue).",
}


def facts(t: dict) -> dict:
    """Per signature: nights seen, runs, hits; per issue: state, closed night."""
    sig: dict = {}
    for r in t["runs"]:
        for m in r["reported"]:
            s = signature(m["type"], m["field"], m["mnemonic"])
            e = sig.setdefault(s, {"nights": set(), "runs": set(), "hits": {}, "mn": m["mnemonic"], "type": m["type"]})
            e["nights"].add(r["night"])
            e["runs"].add(r["run"])
            e["hits"][r["night"]] = e["hits"].get(r["night"], 0) + 1
    return sig


def questions(t: dict) -> list:
    sig, last = facts(t), t["nights"]
    issues = {int(i["ref"].split("#")[1]): i for i in t["issues"]}
    tracked = {i["signature"] for i in t["issues"]}

    def gap3(ns):
        lo, hi = min(ns), max(ns)
        run = best = 0
        for n in range(lo, hi + 1):
            run = run + 1 if n not in ns else 0
            best = max(best, run)
        return best >= 3

    mul = signature("REGMISMATCH", "rd_val", "mul")
    pc = next(s for s, e in sig.items() if e["type"] == "PCMISMATCH")
    csr = next(s for s, e in sig.items() if e["mn"] == "csrrs")
    top = max(sig, key=lambda s: len(sig[s]["runs"]))
    return [
        ("regressions", "Which bugs appeared in night 12 and in no earlier night?",
         {s for s, e in sig.items() if e["nights"] == {last}}),
        ("fixed", "Which bugs were seen in some earlier night but not in night 12?",
         {s for s, e in sig.items() if last not in e["nights"]}),
        ("unverified", "Which closed issues track a bug that still appears in night 12?",
         {n for n, i in issues.items() if i["state"] == "closed" and last in sig[i["signature"]]["nights"]}),
        ("verified", "Which closed issues track a bug that was last seen before the night the issue was closed?",
         {n for n, i in issues.items() if i["state"] == "closed" and max(sig[i["signature"]]["nights"]) < i["closed_night"]}),
        ("untracked", "Which bugs have no issue tracking them?", {s for s in sig if s not in tracked}),
        ("widest", "Which bug appears in the most runs?", {top}),
        ("mul_runs", f"In how many runs does bug {mul} appear?", {len(sig[mul]["runs"])}),
        ("pc_first", f"On which night did bug {pc} first appear?", {min(sig[pc]["nights"])}),
        ("csr_hits", f"How many mismatches with signature {csr} were reported in night 10, across all runs?",
         {sig[csr]["hits"].get(10, 0)}),
        ("came_back", "Which bugs were absent for at least 3 consecutive nights between their first and last appearance?",
         {s for s, e in sig.items() if gap3(e["nights"])}),
    ]


def questions_hard(t: dict) -> list:
    """Multi-hop questions: each joins two or three of runs, signatures, issues and PRs.
    Answers are computed from truth.json and the tracker snapshot, never from the graph."""
    sig, last = facts(t), t["nights"]
    items = json.loads((ROOT / "fixtures" / "campaign" / "github" / "items.json").read_text(encoding="utf-8"))["items"]
    issues = {int(i["ref"].split("#")[1]): i for i in t["issues"]}
    prs = [i for i in items if i["kind"] == "pr"]
    tracked = {i["signature"] for i in t["issues"]}
    open_sigs = {i["signature"] for i in t["issues"] if i["state"] == "open"}
    mul = signature("REGMISMATCH", "rd_val", "mul")
    by_run = {}
    for r in t["runs"]:
        by_run[r["run"]] = (r["program"], {signature(m["type"], m["field"], m["mnemonic"]) for m in r["reported"]})
    return [
        ("pr_unverified", "Which merged pull requests closed an issue whose bug still appears in night 12?",
         {p["number"] for p in prs if p.get("merged_at") for n in p["closes"]
          if issues[n]["state"] == "closed" and last in sig[issues[n]["signature"]]["nights"]}),
        ("cooccur", f"Which other bugs were reported in at least one run that also reported bug {mul}?",
         {s for run, (_, ss) in by_run.items() if mul in ss for s in ss if s != mul}),
        ("after_close", "Which closed issues track a bug that was reported again on a night after the night the issue was closed?",
         {n for n, i in issues.items() if i["state"] == "closed" and max(sig[i["signature"]]["nights"]) > i["closed_night"]}),
        ("late_runs", "Counting every closed issue's bug, in how many distinct runs was that bug reported on a night after its issue was closed?",
         {len({r for n, i in issues.items() if i["state"] == "closed"
               for r, (_, ss) in by_run.items() if i["signature"] in ss and int(r[1:3]) > i["closed_night"]})}),
        ("untracked_runs", "How many distinct runs reported at least one bug that has no issue?",
         {sum(1 for _, ss in by_run.values() if any(x not in tracked for x in ss))}),
        ("clean_programs", "Which programs never reported any bug that has an open issue?",
         {pr for pr in t["programs"] if not any(ss & open_sigs for _, (p2, ss) in by_run.items() if p2 == pr)}),
    ]


GH_REAL = ROOT / "fixtures" / "github"


def questions_real(t=None) -> list:
    """Questions about AVA's own GitHub history (76 issues, 124 PRs, 287 commits). Nothing here was
    generated by this project: the links come from GitHub (`closes`) and the commit messages (`refs`),
    and the answers are computed from the raw snapshot with plain Python."""
    items = json.loads((GH_REAL / "items.json").read_text(encoding="utf-8"))["items"]
    cm = json.loads((GH_REAL / "commits.json").read_text(encoding="utf-8"))["commits"]
    iss = {i["number"]: i for i in items if i["kind"] == "issue"}
    prs = {i["number"]: i for i in items if i["kind"] == "pr"}
    nref = {n: sum(1 for c in cm if n in c["refs"]) for n in iss}
    closers: dict = {}
    for p in prs.values():
        for n in p["closes"]:
            closers.setdefault(n, set()).add(p["number"])
    merged = {n for n, p in prs.items() if p.get("merged_at")}
    return [
        ("r_busy_closed", "Which closed issues are referenced by 5 or more commits?",
         {n for n, i in iss.items() if i["state"] == "closed" and nref[n] >= 5}),
        ("r_pr_busy", "Which merged pull requests close an issue that at least 4 other commits (not the PR's own merge commit) reference?",
         {n for n in merged for k in prs[n]["closes"]
          if sum(1 for c in cm if k in c["refs"] and c.get("merges_pr") != n) >= 4}),
        ("r_open_merged", "Which open issues are referenced by a commit that merges a pull request?",
         {n for n, i in iss.items() if i["state"] == "open"
          and any(n in c["refs"] and c.get("merges_pr") for c in cm)}),
        ("r_two_closers", "Which issues are closed by more than one pull request?",
         {n for n, v in closers.items() if len(v) > 1}),
        ("r_closed_orphans", "How many closed issues are closed by no pull request?",
         {sum(1 for n, i in iss.items() if i["state"] == "closed" and n not in closers)}),
        ("r_merged_noclose", "How many merged pull requests close no issue?",
         {sum(1 for n in merged if not prs[n]["closes"])}),
    ]


def questions_blast(t: dict) -> list:
    """Questions about the Ibex module tree joined to the bug data. Answers come from the hierarchy file and plain
    Python (a walk over parent/child pairs), never from the graph code."""
    from avagraph.rtl import IMPLEMENTED_IN
    doc = json.loads((ROOT / "fixtures" / "rtl" / "ibex_hierarchy.json").read_text(encoding="utf-8"))
    kids: dict = {}
    for p_, c_ in doc["instantiates"]:
        kids.setdefault(p_, set()).add(c_)
    parents: dict = {}
    for p_, c_ in doc["instantiates"]:
        parents.setdefault(c_, set()).add(p_)

    def below(m):                              # m and everything it instantiates, at any depth
        seen, todo = {m}, [m]
        while todo:
            for c_ in kids.get(todo.pop(), ()):
                if c_ not in seen:
                    seen.add(c_)
                    todo.append(c_)
        return seen

    def above(m):                              # module -> steps up to each module that instantiates it
        dist, todo = {m: 0}, [m]
        while todo:
            x = todo.pop(0)
            for p_ in parents.get(x, ()):
                if p_ not in dist:
                    dist[p_] = dist[x] + 1
                    todo.append(p_)
        return dist

    mod_of = {m: mod for mod, names in IMPLEMENTED_IN.items() for m in names.split()}
    sig, last = facts(t), t["nights"]
    issues = {int(i["ref"].split("#")[1]): i for i in t["issues"]}
    tracked = {i["signature"] for i in t["issues"]}
    in_mods = lambda mods: {s for s, e in sig.items() if mod_of.get(e["mn"]) in mods}
    mulh, sb = signature("REGMISMATCH", "rd_val", "mulh"), next(s for s, e in sig.items() if e["mn"] == "sb")
    a1, a2 = above(mod_of["mulh"]), above(mod_of[sig[sb]["mn"]])
    steps = min(a1[x] + a2[x] for x in a1.keys() & a2.keys())
    parent = next(iter(parents["ibex_multdiv_fast"]))
    return [
        ("blast_block", "A change goes into ibex_ex_block. Which bugs are located in ibex_ex_block or in any module it "
                        "instantiates, directly or through other modules?", in_mods(below("ibex_ex_block"))),
        ("who_contains", "Which modules instantiate ibex_alu, directly or through other modules?",
         {m.lower() for m in above("ibex_alu") if m != "ibex_alu"}),
        ("neighbours", "A fix lands in ibex_multdiv_fast. Which bugs are located in the modules that share its parent "
                       "module, leaving out bugs in ibex_multdiv_fast itself?",
         in_mods(below(parent) - below("ibex_multdiv_fast"))),
        ("untracked_below", "Which bugs with no issue are located in ibex_core or in any module below it?",
         {s for s in in_mods(below("ibex_core")) if s not in tracked}),
        ("closed_below", "Which closed issues track a bug that is located under ibex_ex_block and still appears in night "
                         f"{last}?",
         {n for n, i in issues.items() if i["state"] == "closed" and last in sig[i["signature"]]["nights"]
          and i["signature"] in in_mods(below("ibex_ex_block"))}),
        ("tree_distance", f"In the module tree, how many steps up and back down connect the module where bug {mulh} "
                          f"is located to the module where bug {sb} is located, through their nearest common parent?",
         {steps}),
    ]


QSETS = {"base": questions, "hard": questions_hard, "real": questions_real, "blast": questions_blast}


def norm(text: str) -> set:
    m = re.findall(r"^ANSWER:\s*(.*)$", text or "", re.M)
    if not m:
        return {"<no answer line>"}
    vals = set()
    for v in re.split(r"[,\s]+", m[-1].strip().lower()):
        v = v.strip("#`'\".;")
        if v and v != "none":
            vals.add(int(v) if v.isdigit() else v)
    return vals


def check_python() -> None:
    """The MCP server runs under this same Python, so it needs relate-db here."""
    p = subprocess.run([sys.executable, "-c", "import relate"], capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"{sys.executable} cannot import relate (relate-db). Activate the project venv first:\n"
                         f"  .\\.venv\\Scripts\\Activate.ps1   then re-run this command")

EXTRA_BLAST = {
    "relate": EXTRA["relate"].replace("Commit.", "Commit, Module (with INSTANTIATES parent to child, and IMPLEMENTED_IN from Instruction)."),
    "files": "  rtl/ibex_hierarchy.json        the Ibex RTL module tree: \"modules\" and \"instantiates\" ([parent, child] pairs)\n"
             "  rtl/instruction_module.json    mnemonic -> the Ibex module that executes that instruction",
    "cypher": EXTRA["cypher"].replace("Commit)", "Commit, Module) with (Module)-[:INSTANTIATES]->(Module) parent to child "
              "and (Instruction)-[:IMPLEMENTED_IN]->(Module)"),
    "graph": EXTRA["graph"] + " It also holds the Ibex module tree and which module executes each instruction.",
    "sql": EXTRA["sql"].replace("signature_issue)", "signature_issue, modules, instantiates(parent, child), "
                                "implemented_in(mnemonic, module))"),
}


def prepare(args) -> None:
    check_python()
    qset = getattr(args, "set", "base")
    WORK.mkdir(parents=True, exist_ok=True)
    real_store = None
    if qset == "real":                       # a store holding only AVA's real GitHub history
        from avagraph import store as _store
        real_store = WORK / "real_store.rl"
        if real_store.exists():
            real_store.unlink()
        conn = _store.connect(str(real_store))
        _store.ingest_github(conn, GH_REAL)
        conn.close()
    for c in CONDITIONS:
        if c == "relate" and not shutil.which("relate"):
            print("prepare: skipping 'relate' (Relate's CLI is not on PATH; see https://relatedb.ai agent quickstart)")
            continue
        d = _work(qset, c)
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        if qset == "real":
            shutil.copytree(GH_REAL, d / "github")
        else:
            with tarfile.open(ROOT / "fixtures" / "campaign" / "runs.tar.gz") as tf:
                if hasattr(tarfile, "data_filter"):
                    tf.extractall(d, filter="data")
                else:
                    tf.extractall(d)
            for p in (d / "runs").rglob("rtl.jsonl"):
                p.unlink()                  # not needed for these questions; keeps the folders lean
            shutil.copytree(ROOT / "fixtures" / "campaign" / "github", d / "github")
        if qset == "blast":
            from avagraph.rtl import instruction_modules
            shutil.copytree(ROOT / "fixtures" / "rtl", d / "rtl")
            (d / "rtl" / "instruction_module.json").write_text(
                json.dumps({r["m"]: r["module"] for r in instruction_modules()}, indent=1))
        servers = {}
        if c == "sql":
            from avagraph import sqlbase
            db = d / "campaign.sqlite"
            sqlbase.build(db, None if qset == "real" else d / "runs", d / "github",
                           ROOT / "fixtures" / "rtl" if qset == "blast" else None)
            servers["ava-sql"] = {"command": sys.executable,
                                  "args": [str(ROOT / "scripts" / "sql_mcp.py"), "--db", str(db)]}
        elif c == "relate":
            exe = shutil.which("relate")
            shutil.copy(real_store or ROOT / "store" / "campaign.rl", d / "campaign.rl")
            if qset == "blast":
                from avagraph import rtl as _rtl, store as _st
                _c = _st.connect(str(d / "campaign.rl"))
                _rtl.ingest_rtl(_c, ROOT / "fixtures" / "rtl")
                _c.close()
            servers["relate"] = {"command": exe, "args": ["serve", "--mcp", "stdio", "--database", str(d / "campaign.rl"),
                                                          "--read-only"]}
        elif c != "files":
            # A launcher that puts the repo's src/ on the path: works whether or not the package is
            # installed, and needs no "env" (on Windows a partial environment can stop Python starting).
            launcher = d / "ava_graph_mcp.py"
            launcher.write_text(f"import sys\nsys.path.insert(0, {str(ROOT / 'src')!r})\n"
                                "from avagraph.mcp_server import main\nsys.exit(main())\n")
            shutil.copy(real_store or ROOT / "store" / "campaign.rl", d / "campaign.rl")   # opening a store rewrites it; keep the committed one untouched
            if qset == "blast":
                from avagraph import rtl as _rtl, store as _st
                _c = _st.connect(str(d / "campaign.rl"))
                _rtl.ingest_rtl(_c, ROOT / "fixtures" / "rtl")
                _c.close()
            servers["ava-graph"] = {"command": sys.executable,
                                    "args": [str(launcher), "--store", str(d / "campaign.rl")]}
        (d / "mcp.json").write_text(json.dumps({"mcpServers": servers}, indent=1))
    print(f"prepared {len([c for c in CONDITIONS if _work(qset, c).exists()])} setups ({qset}) under {WORK}")


def preflight(cond: str, qset: str = "base") -> None:
    """Start the MCP server exactly as mcp.json says and check it answers, before any agent runs."""
    cfg = json.loads((_work(qset, cond) / "mcp.json").read_text())["mcpServers"]
    for name, srv in cfg.items():
        if name == "relate":
            _preflight_relate(cond, qset, srv)
            continue
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "preflight", "version": "0"}}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "sql" if name == "ava-sql" else "cypher",
                            "arguments": {"query": "SELECT count(*) AS n FROM runs" if name == "ava-sql"
                                          else "MATCH (r:Run) RETURN count(r) AS n"}}}]
        p = subprocess.run([srv["command"], *srv["args"]], cwd=_work(qset, cond), capture_output=True, text=True,
                           input="".join(json.dumps(m) + "\n" for m in msgs), timeout=60)
        out = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
        if len(out) != 3 or out[2]["result"].get("isError"):
            raise SystemExit(f"preflight: MCP server {name} for '{cond}' did not answer.\n"
                             f"command: {srv['command']} {' '.join(srv['args'])}\nstderr: {p.stderr[-1500:]}")
        n = json.loads(out[2]["result"]["content"][0]["text"])["rows"][0]["n"]
        print(f"preflight: {cond}/{name} ok, {len(out[1]['result']['tools'])} tools, {n} runs in the store")


def _preflight_relate(cond: str, qset: str, srv: dict) -> None:
    """Relate's own MCP endpoint: list its tools, then run one read query through read_cypher."""
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "preflight", "version": "0"}}}

    def talk(msgs):
        p = subprocess.run([srv["command"], *srv["args"]], cwd=_work(qset, cond), capture_output=True, text=True,
                           input="".join(json.dumps(m) + "\n" for m in msgs), timeout=60)
        return [json.loads(x) for x in p.stdout.splitlines() if x.strip()], p.stderr[-1500:]

    out, err = talk([init, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}])
    tools = {t["name"]: t for t in (out[1]["result"]["tools"] if len(out) == 2 else [])}
    if "read_cypher" not in tools:
        raise SystemExit(f"preflight: Relate's MCP server for '{cond}' did not list read_cypher.\nstderr: {err}")
    props = tools["read_cypher"].get("inputSchema", {}).get("properties", {})
    arg = next((k for k, v in props.items() if v.get("type") == "string"), "query")
    out, err = talk([init, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                            "params": {"name": "read_cypher", "arguments": {arg: "MATCH (r:Run) RETURN count(r) AS n"}}}])
    text = json.dumps(out[-1]) if out else ""
    if len(out) < 2 or out[-1].get("result", {}).get("isError") or "384" not in text:
        raise SystemExit(f"preflight: read_cypher for '{cond}' did not return 384 runs.\nreply: {text[:600]}\nstderr: {err}")
    print(f"preflight: {cond}/relate ok, tools {sorted(tools)}, 384 runs in the store")


def parse_stream(text: str) -> dict:
    """claude -p --output-format stream-json: the result, the MCP servers' status, and every tool called."""
    res, tools, mcp = {}, {}, {}
    for line in text.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            mcp = {m.get("name"): m.get("status") for m in ev.get("mcp_servers") or []}
        elif ev.get("type") == "assistant":
            for c in (ev.get("message") or {}).get("content") or []:
                if c.get("type") == "tool_use":
                    tools[c["name"]] = tools.get(c["name"], 0) + 1
        elif ev.get("type") == "result":
            res = ev
    return {"result": res, "tools": tools, "mcp": mcp}


def _work(qset: str, cond: str) -> Path:
    return WORK / (qset if qset in ("real", "blast") else "") / cond


def _name(stem: str, qset: str, ext: str) -> str:
    return f"{stem}{'' if qset == 'base' else '_' + qset}{ext}"


def done_keys(path: Path) -> set:
    if not path.exists():
        return set()
    return {(r["q"], r["condition"], r["rep"]) for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r}


def run(args) -> None:
    t = json.loads(TRUTH.read_text(encoding="utf-8"))
    qs = [q for q in QSETS[args.set](t) if not args.only or q[0] in args.only.split(",")]
    conds = args.conditions.split(",")
    log = OUT / _name("agent_runs", args.set, ".jsonl")
    OUT.mkdir(exist_ok=True)
    have = done_keys(log)
    todo = [(q, c, r) for r in range(args.repeat) for q in qs for c in conds if (q[0], c, r) not in have]
    check_python()
    print(f"{len(todo)} runs to do ({len(have)} already in {log.name})")
    for c in conds:
        if c != "files":
            preflight(c, args.set)
    for n, ((qid, text, exp), c, rep) in enumerate(todo, 1):
        d = _work(args.set, c)
        prompt = (PREAMBLE_REAL if args.set == "real" else PREAMBLE).format(
            extra=(EXTRA_BLAST if args.set == "blast" else EXTRA)[c], q=text)
        cmd = [args.claude, "-p", prompt, "--output-format", "stream-json", "--verbose", "--max-turns", str(args.max_turns),
               "--allowedTools", TOOLS[c], "--mcp-config", str(d / "mcp.json"), "--strict-mcp-config"]
        if args.model:
            cmd += ["--model", args.model]
        t0 = time.time()
        try:
            p = subprocess.run(cmd, cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=args.timeout)
            st = parse_stream(p.stdout)
            out = st["result"] or {"result": p.stdout[-1500:], "is_error": True}
        except subprocess.TimeoutExpired:
            st, out = {"tools": {}, "mcp": {}}, {"result": "", "is_error": True, "timeout": True}
        graph_ok = c == "files" or st["mcp"].get(SERVER[c]) == "connected"
        got = norm(out.get("result", ""))
        u = out.get("usage") or {}
        rec = {"q": qid, "condition": c, "rep": rep, "correct": got == exp,
               "expected": sorted(map(str, exp)), "got": sorted(map(str, got)),
               "model": sorted(out.get("modelUsage") or {}), "turns": out.get("num_turns"), "seconds": round(time.time() - t0, 1),
               "cost_usd": out.get("total_cost_usd"),
               "input_tokens": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                               + (u.get("cache_creation_input_tokens") or 0),
               "output_tokens": u.get("output_tokens"), "error": bool(out.get("is_error")),
               "valid": graph_ok, "mcp": st["mcp"], "tools": st["tools"],
               "graph_calls": sum(v for k, v in st["tools"].items() if k.startswith(("mcp__ava-", "mcp__relate"))),
               "answer_text": (out.get("result") or "")[-1500:]}
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        print(f"[{n}/{len(todo)}] {qid:11} {c:6} rep{rep}  {'OK ' if rec['correct'] else 'BAD'}  "
              f"{rec['turns']} turns  {rec['seconds']}s  {rec['input_tokens']} in-tokens  "
              f"graph calls {rec['graph_calls']}" + ("" if graph_ok else "  ** MCP NOT CONNECTED: run excluded **"))
        if not graph_ok:
            print("stopping: the agent could not reach the graph; fix the MCP setup and re-run (results so far are kept)")
            return


def report(args) -> None:
    log = OUT / _name("agent_runs", args.set, ".jsonl")
    if not log.exists():
        raise SystemExit(f"no results yet: {log} does not exist; run `agent_eval.py run` first")
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x]
    dropped = sum(1 for r in rows if not r.get("valid", False))
    rows = [r for r in rows if r.get("valid", False)]
    if dropped:
        print(f"excluded {dropped} runs where the agent could not reach the graph (or that predate the check)")
    summary = {}
    for c in CONDITIONS:
        rs = [r for r in rows if r["condition"] == c]
        if not rs:
            continue
        med = lambda k: statistics.median([r[k] for r in rs if r.get(k) is not None] or [0])
        summary[c] = {"runs": len(rs), "accuracy": round(sum(r["correct"] for r in rs) / len(rs), 3),
                      "median_turns": med("turns"), "median_seconds": med("seconds"),
                      "median_input_tokens": med("input_tokens"),
                      "total_cost_usd": round(sum(r.get("cost_usd") or 0 for r in rs), 2),
                      "errors": sum(r["error"] for r in rs),
                      "median_graph_calls": med("graph_calls"),
                      "by_question": {q: f"{sum(r['correct'] for r in rs if r['q'] == q)}/{sum(1 for r in rs if r['q'] == q)}"
                                      for q in dict.fromkeys(r["q"] for r in rows)}}
    models = sorted({m for r in rows for m in r.get("model") or []})
    if models:
        summary["_models"] = models
        print("model(s):", ", ".join(models))
    (OUT / _name("agent_eval", args.set, ".json")).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    for c, s in ((k, v) for k, v in summary.items() if not k.startswith("_")):
        print(f"{c:6} accuracy {s['accuracy']:.0%}  median {s['median_turns']} turns, {s['median_seconds']}s, "
              f"{s['median_input_tokens']:,} input tokens  cost ${s['total_cost_usd']}  errors {s['errors']}")
    plot({k: v for k, v in summary.items() if not k.startswith('_')}, args.set)


def plot(summary: dict, qset: str = 'base') -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("chart skipped: pip install matplotlib (or pip install -e .[eval]) and re-run `report`")
        return
    ink, muted, grid = "#1f1f1f", "#6b6b6b", "#e6e6e6"
    color = {"files": "#f47230", "cypher": "#00b894", "graph": "#257de0", "sql": "#8e5bd6", "relate": "#d6336c"}
    label = {"files": "Files only", "cypher": "Graph, raw Cypher", "graph": "Graph, named questions", "sql": "SQLite, raw SQL", "relate": "Relate's own MCP"}
    cs = list(summary)
    panels = [("accuracy", "Answers fully correct", lambda v: f"{v:.0%}"),
              ("median_input_tokens", "Input tokens per question (median)", lambda v: f"{v / 1e3:,.0f}k"),
              ("median_turns", "Agent turns per question (median)", lambda v: f"{v:g}")]
    plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": muted, "xtick.color": muted, "ytick.color": muted})
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8))
    for ax, (key, title, fmt) in zip(axes, panels):
        vals = [summary[c][key] for c in cs]
        bars = ax.bar(range(len(cs)), vals, width=0.6, color=[color[c] for c in cs], edgecolor="white", linewidth=2)
        for b, v in zip(bars, vals):
            ax.annotate(fmt(v), (b.get_x() + b.get_width() / 2, v), xytext=(0, 4), textcoords="offset points",
                        ha="center", color=ink, fontsize=10)
        ax.set_xticks(range(len(cs)))
        ax.set_xticklabels([label[c].replace(", ", ",\n") for c in cs], color=ink)
        ax.set_ylim(0, max(vals) * 1.2 if max(vals) else 1)
        ax.yaxis.set_visible(False)
        ax.spines["left"].set_visible(False)
        ax.set_title(title, loc="left", color=ink, fontsize=11, pad=10)
    fig.tight_layout()
    fig.savefig(OUT / _name("agent_eval", qset, ".png"), dpi=160, facecolor="white")
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("prepare")
    pp.add_argument("--set", choices=list(QSETS), default="base")
    p = sub.add_parser("run")
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--conditions", default=",".join(DEFAULT_RUN), help="any of: " + ", ".join(CONDITIONS))
    p.add_argument("--set", choices=list(QSETS), default="base",
                   help="base: 10 single-hop questions; hard: 6 multi-hop joins across runs, issues and PRs; real: 6 questions on AVA's own GitHub history")
    p.add_argument("--only", help="comma-separated question ids")
    p.add_argument("--max-turns", type=int, default=30)
    p.add_argument("--timeout", type=int, default=600, help="seconds per run")
    p.add_argument("--model")
    p.add_argument("--claude", default=shutil.which("claude") or "claude")
    r = sub.add_parser("report")
    r.add_argument("--set", choices=list(QSETS), default="base")
    q = sub.add_parser("questions")
    q.add_argument("--set", choices=list(QSETS), default="base")
    a = ap.parse_args(argv)
    if a.cmd == "questions":
        for qid, text, exp in QSETS[a.set](json.loads(TRUTH.read_text(encoding="utf-8"))):
            print(f"{qid:11} {text}\n{'':11} expected: {sorted(map(str, exp))}")
        return 0
    {"prepare": prepare, "run": run, "report": report}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
