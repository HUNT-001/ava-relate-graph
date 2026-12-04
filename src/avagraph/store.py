"""Write AVA artefacts into a Relate graph store, idempotently.

Graph model
-----------
  (:Run {id})-[:HAS_REPORT]->(:Report {path, status, seed, tool})
  (:Report)-[:COMPARED {side}]->(:Log {sha256})          side = rtl | iss
  (:Report)-[:FOUND]->(:Mismatch {id, type, field, step, rtl_value, iss_value, ...})
  (:Mismatch)-[:INSTANCE_OF]->(:Signature {id, type, field, mnemonic})
  (:Mismatch)-[:AT]->(:PC {addr})
  (:Signature)-[:ON]->(:Instruction {mnemonic})
  (:Run)-[:EXECUTED {count}]->(:Instruction)              from the ISS commit log
  (:Signature)-[:TRACKED_BY]->(:Issue {ref, title, url})   added with `avag link`
  (:Report)-[:NOT_COMPARED {side}]->(:Field {name})       a field one side never reported

Run.source comes from run_manifest.json ("ibex-vs-spike", "synthetic", ...).

Every write is a MERGE on a natural key, so ingesting the same run twice
changes nothing and a re-run with new reports only adds what is new.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import relate

from . import isa
from .model import ReportRec, discover, executed_counts, load_report

DEFAULT_STORE = "store/ava.rl"

SCHEMA = [
    "CREATE CONSTRAINT run_id IF NOT EXISTS FOR (n:Run) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT report_path IF NOT EXISTS FOR (n:Report) REQUIRE n.path IS UNIQUE",
    "CREATE CONSTRAINT mismatch_id IF NOT EXISTS FOR (n:Mismatch) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT signature_id IF NOT EXISTS FOR (n:Signature) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT instr_m IF NOT EXISTS FOR (n:Instruction) REQUIRE n.mnemonic IS UNIQUE",
    "CREATE CONSTRAINT pc_addr IF NOT EXISTS FOR (n:PC) REQUIRE n.addr IS UNIQUE",
    "CREATE CONSTRAINT log_sha IF NOT EXISTS FOR (n:Log) REQUIRE n.sha256 IS UNIQUE",
    "CREATE CONSTRAINT field_name IF NOT EXISTS FOR (n:Field) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT issue_ref IF NOT EXISTS FOR (n:Issue) REQUIRE n.ref IS UNIQUE",
]


def connect(path: str = DEFAULT_STORE):
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = relate.connect(path)
    for stmt in SCHEMA:
        conn.execute(stmt)
    return conn


def seed_reference(conn, isa_name: str = "rv32im") -> int:
    """Create one Instruction node per mnemonic of the reference ISA, so
    'never executed' is a question the graph can answer."""
    names = list(isa.REFERENCE[isa_name])
    conn.execute("UNWIND $ms AS m MERGE (i:Instruction {mnemonic: m}) SET i.isa = $isa",
                 {"ms": names, "isa": isa_name})
    return len(names)


def write_report(conn, rep: ReportRec) -> int:
    conn.execute(
        """MERGE (r:Run {id: $run})
           MERGE (p:Report {path: $path})
           SET p.status = $status, p.seed = $seed, p.tool = $tool,
               p.schema_version = $sv, p.total_steps = $steps
           MERGE (r)-[:HAS_REPORT]->(p)""",
        {"run": rep.run_id, "path": rep.path, "status": rep.status, "seed": rep.seed,
         "tool": rep.tool, "sv": rep.schema_version, "steps": rep.total_steps})
    for side, sha in (("rtl", rep.rtl_sha256), ("iss", rep.iss_sha256)):
        if sha:
            conn.execute(
                """MATCH (p:Report {path: $path}) MERGE (l:Log {sha256: $sha})
                   MERGE (p)-[:COMPARED {side: $side}]->(l)""",
                {"path": rep.path, "sha": sha, "side": side})
    for reason in rep.incomplete_reasons:
        # AGENT_D writes field_not_reported:<field>:<side>
        parts = reason.split(":")
        if len(parts) == 3 and parts[0] == "field_not_reported":
            conn.execute(
                """MATCH (p:Report {path: $path}) MERGE (f:Field {name: $f})
                   MERGE (p)-[:NOT_COMPARED {side: $side}]->(f)""",
                {"path": rep.path, "f": parts[1], "side": parts[2]})
    for m in rep.mismatches:
        conn.execute(
            """MATCH (p:Report {path: $path})
               MERGE (x:Mismatch {id: $id})
               SET x.type = $type, x.severity = $sev, x.step = $step, x.field = $field,
                   x.rtl_value = $rv, x.iss_value = $iv, x.description = $desc,
                   x.repro_cmd = $repro, x.run_id = $run
               MERGE (p)-[:FOUND]->(x)
               MERGE (s:Signature {id: $sig})
               SET s.type = $type, s.field = $field, s.mnemonic = $mn
               MERGE (x)-[:INSTANCE_OF]->(s)
               MERGE (i:Instruction {mnemonic: $mn})
               MERGE (s)-[:ON]->(i)""",
            {"path": rep.path, "id": m.id, "type": m.type, "sev": m.severity,
             "step": m.step, "field": m.field, "rv": m.rtl_value, "iv": m.iss_value,
             "desc": m.description, "repro": m.repro_cmd, "run": m.run_id,
             "sig": m.signature, "mn": m.mnemonic})
        if m.pc:
            conn.execute(
                """MATCH (x:Mismatch {id: $id}) MERGE (pc:PC {addr: $pc})
                   MERGE (x)-[:AT]->(pc)""", {"id": m.id, "pc": m.pc})
    return len(rep.mismatches)


def write_coverage(conn, run_id: str, counts: dict) -> None:
    rows = [{"m": k, "n": v} for k, v in counts.items()]
    conn.execute(
        """MERGE (r:Run {id: $run})
           WITH r UNWIND $rows AS row
           MERGE (i:Instruction {mnemonic: row.m})
           MERGE (r)-[e:EXECUTED]->(i)
           SET e.count = row.n""",
        {"run": run_id, "rows": rows})


def ingest(conn, root: Path, base: Optional[Path] = None) -> dict:
    """Ingest every run directory under `root`. Paths are stored relative to
    `base` (default: current directory) so the store is portable."""
    base = Path(base or Path.cwd()).resolve()
    stats = {"runs": 0, "reports": 0, "mismatches": 0, "commitlogs": 0}
    for run_id, reports, logs in discover(root):
        stats["runs"] += 1
        run_dir = Path(reports[0]).parent
        conn.execute("MERGE (r:Run {id: $id}) SET r.sort_key = $k, r.source = $src",
                     {"id": run_id, "k": _sort_key(run_dir, run_id), "src": _manifest(run_dir).get("source")})
        for rp in reports:
            rep = load_report(Path(rp), run_id)
            rep.path = _rel(rp, base)
            stats["mismatches"] += write_report(conn, rep)
            stats["reports"] += 1
        merged: dict = {}
        for lp in logs:
            # the ISS log is the golden view of what the program executed
            if "rtl" in lp.name:
                continue
            for k, v in executed_counts(lp).items():
                merged[k] = merged.get(k, 0) + v
            stats["commitlogs"] += 1
        if merged:
            write_coverage(conn, run_id, merged)
    return stats


def _sort_key(run_dir: Path, run_id: str) -> str:
    """Order runs by AVA's run_manifest.json started_at when present, else by id."""
    started = _manifest(run_dir).get("started_at")
    return str(started) if started else run_id


def _manifest(run_dir: Path) -> dict:
    mf = run_dir / "run_manifest.json"
    return json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {}


def link_issue(conn, sig: str, ref: str, title: str = "", url: str = "") -> bool:
    rows = list(conn.execute(
        """MATCH (s:Signature) WHERE s.id STARTS WITH $sig
           MERGE (i:Issue {ref: $ref}) SET i.title = $title, i.url = $url
           MERGE (s)-[:TRACKED_BY]->(i) RETURN count(s) AS n""",
        {"sig": sig, "ref": ref, "title": title, "url": url}))
    return bool(rows and rows[0]["n"])


def _rel(p: Path, base: Path) -> str:
    p = Path(p).resolve()
    try:
        return p.relative_to(base).as_posix()
    except ValueError:
        return p.as_posix()
