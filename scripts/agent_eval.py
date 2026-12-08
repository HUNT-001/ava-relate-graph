"""Does connected context make a coding agent more reliable? Measure it.

  python scripts/agent_eval.py prepare                  # work folders under %TEMP%/ava-eval
  python scripts/agent_eval.py run --repeat 3           # resumable; appends results/agent_runs.jsonl
  python scripts/agent_eval.py report                   # results/agent_eval.json + chart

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
CONDITIONS = ["files", "cypher", "graph"]
TOOLS = {
    "files": "Read,Grep,Glob,Write,Bash(python:*),Bash(python3:*)",
    "cypher": "Read,Grep,Glob,Write,Bash(python:*),Bash(python3:*),mcp__ava-graph__cypher",
    "graph": "Read,Grep,Glob,Write,Bash(python:*),Bash(python3:*),mcp__ava-graph",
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
EXTRA = {
    "files": "",
    "cypher": "The same data is loaded in a Relate graph store; the ava-graph MCP server's cypher tool queries it "
              "(labels: Run, Report, Mismatch, Signature, Instruction, Issue, PR, Commit).",
    "graph": "The same data is loaded in a Relate graph store; use the ava-graph MCP server's tools.",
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


def prepare(args) -> None:
    check_python()
    WORK.mkdir(parents=True, exist_ok=True)
    for c in CONDITIONS:
        d = WORK / c
        if d.exists():
            shutil.rmtree(d)
        d.mkdir()
        with tarfile.open(ROOT / "fixtures" / "campaign" / "runs.tar.gz") as tf:
            if hasattr(tarfile, "data_filter"):
                tf.extractall(d, filter="data")
            else:
                tf.extractall(d)
        for p in (d / "runs").rglob("rtl.jsonl"):
            p.unlink()                      # not needed for these questions; keeps the folders lean
        shutil.copytree(ROOT / "fixtures" / "campaign" / "github", d / "github")
        servers = {}
        if c != "files":
            # A launcher that puts the repo's src/ on the path: works whether or not the package is
            # installed, and needs no "env" (on Windows a partial environment can stop Python starting).
            launcher = d / "ava_graph_mcp.py"
            launcher.write_text(f"import sys\nsys.path.insert(0, {str(ROOT / 'src')!r})\n"
                                "from avagraph.mcp_server import main\nsys.exit(main())\n")
            shutil.copy(ROOT / "store" / "campaign.rl", d / "campaign.rl")   # opening a store rewrites it; keep the committed one untouched
            servers["ava-graph"] = {"command": sys.executable,
                                    "args": [str(launcher), "--store", str(d / "campaign.rl")]}
        (d / "mcp.json").write_text(json.dumps({"mcpServers": servers}, indent=1))
    print(f"prepared {', '.join(CONDITIONS)} under {WORK}")


def preflight(cond: str) -> None:
    """Start the MCP server exactly as mcp.json says and check it answers, before any agent runs."""
    cfg = json.loads((WORK / cond / "mcp.json").read_text())["mcpServers"]
    for name, srv in cfg.items():
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "preflight", "version": "0"}}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "cypher", "arguments": {"query": "MATCH (r:Run) RETURN count(r) AS n"}}}]
        p = subprocess.run([srv["command"], *srv["args"]], cwd=WORK / cond, capture_output=True, text=True,
                           input="".join(json.dumps(m) + "\n" for m in msgs), timeout=60)
        out = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
        if len(out) != 3 or out[2]["result"].get("isError"):
            raise SystemExit(f"preflight: MCP server {name} for '{cond}' did not answer.\n"
                             f"command: {srv['command']} {' '.join(srv['args'])}\nstderr: {p.stderr[-1500:]}")
        n = json.loads(out[2]["result"]["content"][0]["text"])["rows"][0]["n"]
        print(f"preflight: {cond}/{name} ok, {len(out[1]['result']['tools'])} tools, {n} runs in the store")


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


def done_keys(path: Path) -> set:
    if not path.exists():
        return set()
    return {(r["q"], r["condition"], r["rep"]) for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r}


def run(args) -> None:
    t = json.loads(TRUTH.read_text(encoding="utf-8"))
    qs = [q for q in questions(t) if not args.only or q[0] in args.only.split(",")]
    conds = args.conditions.split(",")
    log = OUT / "agent_runs.jsonl"
    OUT.mkdir(exist_ok=True)
    have = done_keys(log)
    todo = [(q, c, r) for r in range(args.repeat) for q in qs for c in conds if (q[0], c, r) not in have]
    check_python()
    print(f"{len(todo)} runs to do ({len(have)} already in {log.name})")
    for c in conds:
        if c != "files":
            preflight(c)
    for n, ((qid, text, exp), c, rep) in enumerate(todo, 1):
        d = WORK / c
        prompt = PREAMBLE.format(extra=EXTRA[c], q=text)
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
        graph_ok = c == "files" or st["mcp"].get("ava-graph") == "connected"
        got = norm(out.get("result", ""))
        u = out.get("usage") or {}
        rec = {"q": qid, "condition": c, "rep": rep, "correct": got == exp,
               "expected": sorted(map(str, exp)), "got": sorted(map(str, got)),
               "turns": out.get("num_turns"), "seconds": round(time.time() - t0, 1),
               "cost_usd": out.get("total_cost_usd"),
               "input_tokens": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                               + (u.get("cache_creation_input_tokens") or 0),
               "output_tokens": u.get("output_tokens"), "error": bool(out.get("is_error")),
               "valid": graph_ok, "mcp": st["mcp"], "tools": st["tools"],
               "graph_calls": sum(v for k, v in st["tools"].items() if k.startswith("mcp__ava-graph")),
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
    log = OUT / "agent_runs.jsonl"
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
    (OUT / "agent_eval.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    for c, s in summary.items():
        print(f"{c:6} accuracy {s['accuracy']:.0%}  median {s['median_turns']} turns, {s['median_seconds']}s, "
              f"{s['median_input_tokens']:,} input tokens  cost ${s['total_cost_usd']}  errors {s['errors']}")
    plot(summary)


def plot(summary: dict) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("chart skipped: pip install matplotlib (or pip install -e .[eval]) and re-run `report`")
        return
    ink, muted, grid = "#1f1f1f", "#6b6b6b", "#e6e6e6"
    color = {"files": "#f47230", "cypher": "#00b894", "graph": "#257de0"}
    label = {"files": "Files only", "cypher": "Graph, raw Cypher", "graph": "Graph, named questions"}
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
    fig.savefig(OUT / "agent_eval.png", dpi=160, facecolor="white")
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare")
    p = sub.add_parser("run")
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--conditions", default=",".join(CONDITIONS))
    p.add_argument("--only", help="comma-separated question ids")
    p.add_argument("--max-turns", type=int, default=30)
    p.add_argument("--timeout", type=int, default=600, help="seconds per run")
    p.add_argument("--model")
    p.add_argument("--claude", default=shutil.which("claude") or "claude")
    sub.add_parser("report")
    sub.add_parser("questions")
    a = ap.parse_args(argv)
    if a.cmd == "questions":
        for qid, text, exp in questions(json.loads(TRUTH.read_text(encoding="utf-8"))):
            print(f"{qid:11} {text}\n{'':11} expected: {sorted(map(str, exp))}")
        return 0
    {"prepare": prepare, "run": run, "report": report}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
