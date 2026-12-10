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
  (:Commit {sha})-[:REFERENCES]->(:Issue|:PR {ref})        from `avag github` (#NNN in messages)
  (:Commit)-[:MERGES]->(:PR)-[:CLOSES]->(:Issue)
  (:Run)-[:AT_COMMIT]->(:Commit)                           the AVA commit a real run was recorded at
  (:Module)-[:INSTANTIATES]->(:Module)                     Ibex RTL hierarchy, added with `avag rtl` (see rtl.py)
  (:Instruction)-[:IMPLEMENTED_IN]->(:Module)              which block executes it (an annotation, see rtl.py)

Run.source and Run.night come from run_manifest.json ("ibex-vs-spike", "synthetic", ...).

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
    "CREATE CONSTRAINT fingerprint_id IF NOT EXISTS FOR (n:Fingerprint) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT instr_m IF NOT EXISTS FOR (n:Instruction) REQUIRE n.mnemonic IS UNIQUE",
    "CREATE CONSTRAINT pc_addr IF NOT EXISTS FOR (n:PC) REQUIRE n.addr IS UNIQUE",
    "CREATE CONSTRAINT log_sha IF NOT EXISTS FOR (n:Log) REQUIRE n.sha256 IS UNIQUE",
    "CREATE CONSTRAINT field_name IF NOT EXISTS FOR (n:Field) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT pr_ref IF NOT EXISTS FOR (n:PR) REQUIRE n.ref IS UNIQUE",
    "CREATE CONSTRAINT commit_sha IF NOT EXISTS FOR (n:Commit) REQUIRE n.sha IS UNIQUE",
    "CREATE CONSTRAINT module_name IF NOT EXISTS FOR (n:Module) REQUIRE n.name IS UNIQUE",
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
        if m.fingerprint:
            conn.execute(
                """MATCH (x:Mismatch {id: $id}) MATCH (s:Signature {id: $sig})
                   MERGE (f:Fingerprint {id: $fp}) SET f.mask = $mask
                   MERGE (f)-[:REFINES]->(s) MERGE (x)-[:HAS_FINGERPRINT]->(f)""",
                {"id": m.id, "sig": m.signature, "fp": m.fingerprint, "mask": m.mask})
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
        run_id = _manifest(run_dir).get("run_id") or run_id   # dir names repeat across nights
        mf = _manifest(run_dir)
        conn.execute("MERGE (r:Run {id: $id}) SET r.sort_key = $k, r.source = $src, r.night = $night",
                     {"id": run_id, "k": _sort_key(run_dir, run_id), "src": mf.get("source"),
                      "night": mf.get("night")})
        commit = _manifest(run_dir).get("ava_commit")
        if commit:
            conn.execute("""MATCH (r:Run {id: $id}) MERGE (c:Commit {sha: $sha})
                            MERGE (r)-[:AT_COMMIT]->(c)""", {"id": run_id, "sha": commit})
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
    """Track the signature `sig` (full id or a unique prefix of at least 4 hex
    characters) with issue `ref`. Raises ValueError if the prefix is too short
    or matches more than one signature; returns False if it matches none."""
    sig = (sig or "").strip().lower()
    if len(sig) < 4:
        raise ValueError("signature prefix must be at least 4 characters")
    ids = [r["id"] for r in conn.execute(
        "MATCH (s:Signature) WHERE s.id STARTS WITH $sig RETURN s.id AS id", {"sig": sig})]
    if len(ids) > 1:
        raise ValueError(f"{sig!r} matches {len(ids)} signatures; give more characters")
    if not ids:
        return False
    conn.execute(
        """MATCH (s:Signature {id: $id})
           MERGE (i:Issue {ref: $ref}) SET i.title = $title, i.url = $url
           MERGE (s)-[:TRACKED_BY]->(i)""",
        {"id": ids[0], "ref": ref, "title": title, "url": url})
    return True


def _rel(p: Path, base: Path) -> str:
    p = Path(p).resolve()
    try:
        return p.relative_to(base).as_posix()
    except ValueError:
        return p.as_posix()


def ingest_github(conn, root: Path) -> dict:
    """Load a scripts/export_github.py snapshot: issues, PRs, the commits that
    name them, and which PR closes which issue. An issue whose text holds an
    existing signature id is linked to it with TRACKED_BY; nothing is guessed."""
    root = Path(root)
    items_doc = json.loads((root / "items.json").read_text(encoding="utf-8"))
    commits_doc = json.loads((root / "commits.json").read_text(encoding="utf-8"))
    repo = items_doc["repo"]
    ref = lambda n: f"{repo}#{n}"
    items = items_doc["items"]
    kind = {it["number"]: it["kind"] for it in items}
    for label, k in (("Issue", "issue"), ("PR", "pr")):
        rows = [{"ref": ref(it["number"]), "n": it["number"], "title": it["title"],
                 "state": it["state"], "url": it["url"], "created": it["created_at"],
                 "closed": it["closed_at"], "merged": it.get("merged_at")}
                for it in items if it["kind"] == k]
        conn.execute(f"""UNWIND $rows AS row MERGE (i:{label} {{ref: row.ref}})
                         SET i.number = row.n, i.title = row.title, i.state = row.state,
                             i.url = row.url, i.created_at = row.created,
                             i.closed_at = row.closed, i.merged_at = row.merged""", {"rows": rows})
    closes = [{"pr": ref(it["number"]), "is": ref(n)} for it in items
              for n in it.get("closes", []) if kind.get(n) == "issue"]
    conn.execute("""UNWIND $rows AS row MATCH (p:PR {ref: row.pr}), (i:Issue {ref: row.is})
                    MERGE (p)-[:CLOSES]->(i)""", {"rows": closes})
    crow, refs, merges = [], [], []
    for c in commits_doc["commits"]:
        crow.append({"sha": c["sha"], "date": c["date"], "subject": c["subject"]})
        for n in c["refs"]:
            if n in kind:
                refs.append({"sha": c["sha"], "ref": ref(n), "pr": kind[n] == "pr"})
        if c.get("merges_pr") in kind:
            merges.append({"sha": c["sha"], "ref": ref(c["merges_pr"])})
    conn.execute("""UNWIND $rows AS row MERGE (c:Commit {sha: row.sha})
                    SET c.date = row.date, c.subject = row.subject""", {"rows": crow})
    conn.execute("""UNWIND $rows AS row MATCH (c:Commit {sha: row.sha}) WITH c, row WHERE NOT row.pr
                    MATCH (i:Issue {ref: row.ref}) MERGE (c)-[:REFERENCES]->(i)""", {"rows": refs})
    conn.execute("""UNWIND $rows AS row MATCH (c:Commit {sha: row.sha}) WITH c, row WHERE row.pr
                    MATCH (p:PR {ref: row.ref}) MERGE (c)-[:REFERENCES]->(p)""", {"rows": refs})
    conn.execute("""UNWIND $rows AS row MATCH (c:Commit {sha: row.sha}), (p:PR {ref: row.ref})
                    MERGE (c)-[:MERGES]->(p)""", {"rows": merges})
    tracked = [{"ref": ref(it["number"]), "sig": h} for it in items if it["kind"] == "issue"
               for h in it.get("hex12", [])]
    linked = list(conn.execute("""UNWIND $rows AS row MATCH (s:Signature {id: row.sig}), (i:Issue {ref: row.ref})
                                  MERGE (s)-[:TRACKED_BY]->(i) RETURN count(*) AS n""", {"rows": tracked}))
    return {"issues": sum(it["kind"] == "issue" for it in items),
            "prs": sum(it["kind"] == "pr" for it in items), "commits": len(crow),
            "closes": len(closes), "references": len(refs),
            "signature_links": linked[0]["n"] if linked else 0}
