"""The same data as the graph, in plain SQLite: the baseline the graph is compared against.

Built from the same parser and the same GitHub snapshot, with one table per node kind and a join table per
relationship, and the indexes a person would add. It exists to answer one question fairly: does the agent
do better with a graph than with an ordinary database holding the same facts?
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

from .model import discover, load_report
from .rtl import MAX_DEPTH, _nearest, instruction_modules
from .store import _manifest

SCHEMA_TEXT = (
    "SQLite tables. runs(id, night, started_at, program, config, source); "
    "mismatches(id, run_id, step, type, field, mnemonic, signature, pc, rtl_value, iss_value); "
    "issues(number, ref, title, state, created_at, closed_at); prs(number, ref, title, state, merged_at); "
    "pr_closes(pr_number, issue_number); commits(sha, date, subject); commit_refs(sha, number) "
    "(issue or PR numbers a commit message mentions); commit_merges(sha, pr_number); "
    "signature_issue(signature, issue_number) (the bug an issue tracks). "
    "modules(name, file); instantiates(parent, child) (module A instantiates module B); "
    "implemented_in(mnemonic, module) (which block executes an instruction). "
    "A signature is the 12-hex bug id. runs.night is 1-12 for campaign runs; started_at is ISO text."
)

DDL = """
CREATE TABLE runs(id TEXT PRIMARY KEY, night INTEGER, started_at TEXT, program TEXT, config INTEGER, source TEXT);
CREATE TABLE mismatches(id TEXT PRIMARY KEY, run_id TEXT, step INTEGER, type TEXT, field TEXT, mnemonic TEXT,
                        signature TEXT, pc TEXT, rtl_value TEXT, iss_value TEXT);
CREATE TABLE issues(number INTEGER PRIMARY KEY, ref TEXT, title TEXT, state TEXT, created_at TEXT, closed_at TEXT);
CREATE TABLE prs(number INTEGER PRIMARY KEY, ref TEXT, title TEXT, state TEXT, merged_at TEXT);
CREATE TABLE pr_closes(pr_number INTEGER, issue_number INTEGER);
CREATE TABLE commits(sha TEXT PRIMARY KEY, date TEXT, subject TEXT);
CREATE TABLE commit_refs(sha TEXT, number INTEGER);
CREATE TABLE commit_merges(sha TEXT, pr_number INTEGER);
CREATE TABLE signature_issue(signature TEXT, issue_number INTEGER);
CREATE TABLE modules(name TEXT PRIMARY KEY, file TEXT);
CREATE TABLE instantiates(parent TEXT, child TEXT);
CREATE TABLE implemented_in(mnemonic TEXT, module TEXT);
CREATE INDEX inst_p ON instantiates(parent); CREATE INDEX inst_c ON instantiates(child);
CREATE INDEX mm_sig ON mismatches(signature); CREATE INDEX mm_run ON mismatches(run_id);
CREATE INDEX cr_num ON commit_refs(number); CREATE INDEX pc_issue ON pr_closes(issue_number);
CREATE INDEX si_issue ON signature_issue(issue_number);
"""


def build(db: Path, runs_root: Optional[Path] = None, github_root: Optional[Path] = None,
          rtl_root: Optional[Path] = None) -> dict:
    db = Path(db)
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    con.executescript(DDL)
    n_runs = n_mm = 0
    if runs_root:
        for run_id, reports, _logs in discover(Path(runs_root)):
            run_dir = Path(reports[0]).parent
            mf = _manifest(run_dir)
            rid = mf.get("run_id") or run_id
            con.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?)",
                        (rid, mf.get("night"), mf.get("started_at"), mf.get("program"), mf.get("config"), mf.get("source")))
            n_runs += 1
            for rp in reports:
                for m in load_report(Path(rp), rid).mismatches:
                    con.execute("INSERT OR REPLACE INTO mismatches VALUES (?,?,?,?,?,?,?,?,?,?)",
                                (m.id, rid, m.step, m.type, m.field, m.mnemonic, m.signature, m.pc, m.rtl_value, m.iss_value))
                    n_mm += 1
    if github_root:
        root = Path(github_root)
        doc = json.loads((root / "items.json").read_text(encoding="utf-8"))
        commits = json.loads((root / "commits.json").read_text(encoding="utf-8"))["commits"]
        repo = doc["repo"]
        kind = {it["number"]: it["kind"] for it in doc["items"]}
        for it in doc["items"]:
            ref = f"{repo}#{it['number']}"
            if it["kind"] == "issue":
                con.execute("INSERT INTO issues VALUES (?,?,?,?,?,?)",
                            (it["number"], ref, it["title"], it["state"], it["created_at"], it["closed_at"]))
                for h in it.get("hex12", []):
                    con.execute("INSERT INTO signature_issue VALUES (?,?)", (h, it["number"]))
            else:
                con.execute("INSERT INTO prs VALUES (?,?,?,?,?)",
                            (it["number"], ref, it["title"], it["state"], it.get("merged_at")))
                for n in it.get("closes", []):
                    if kind.get(n) == "issue":
                        con.execute("INSERT INTO pr_closes VALUES (?,?)", (it["number"], n))
        for c in commits:
            con.execute("INSERT INTO commits VALUES (?,?,?)", (c["sha"], c["date"], c["subject"]))
            for n in c["refs"]:
                if n in kind:
                    con.execute("INSERT INTO commit_refs VALUES (?,?)", (c["sha"], n))
            if c.get("merges_pr") in kind:
                con.execute("INSERT INTO commit_merges VALUES (?,?)", (c["sha"], c["merges_pr"]))
    if rtl_root:
        doc = json.loads((Path(rtl_root) / "ibex_hierarchy.json").read_text(encoding="utf-8"))
        known = {m["name"] for m in doc["modules"]}
        con.executemany("INSERT INTO modules VALUES (?,?)", [(m["name"], m["file"]) for m in doc["modules"]])
        con.executemany("INSERT INTO instantiates VALUES (?,?)", doc["instantiates"])
        con.executemany("INSERT INTO implemented_in VALUES (?,?)",
                        [(r["m"], r["module"]) for r in instruction_modules() if r["module"] in known])
    con.commit()
    con.close()
    return {"runs": n_runs, "mismatches": n_mm}


def query_readonly(db: str, sql: str, limit: int = 200) -> list:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        con.execute("PRAGMA query_only = ON")
        cur = con.execute(sql)
        cols = [c[0] for c in cur.description or []]
        return [dict(zip(cols, r)) for r in cur.fetchmany(limit)]
    finally:
        con.close()


BLAST_SQL = """
WITH RECURSIVE
  above(a, n) AS (SELECT :m, 0 UNION SELECT i.parent, above.n + 1 FROM instantiates i JOIN above ON i.child = above.a
                  WHERE above.n < :up),
  below(a, c, n) AS (SELECT a, a, 0 FROM above UNION SELECT below.a, i.child, below.n + 1 FROM instantiates i
                     JOIN below ON i.parent = below.c WHERE below.n < :depth)
SELECT DISTINCT mm.signature AS signature, below.c AS module, below.a AS via, above.n + below.n AS hops
FROM above JOIN below ON below.a = above.a
JOIN implemented_in ii ON ii.module = below.c
JOIN (SELECT DISTINCT signature, mnemonic FROM mismatches) mm ON mm.mnemonic = ii.mnemonic
"""


def blast_sql(db: str, module: str, up: int = 1) -> list:
    """The graph's blast-radius question, written for SQLite with recursive CTEs: bugs to re-check for a change in `module`."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        cur = con.execute(BLAST_SQL, {"m": module, "up": up, "depth": MAX_DEPTH})
        cols = [c[0] for c in cur.description]
        return _nearest([dict(zip(cols, r)) for r in cur.fetchall()])
    finally:
        con.close()
