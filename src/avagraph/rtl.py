"""The design's module hierarchy, and the blast radius of a change to one module.

Graph additions
---------------
  (:Module {name, file, repo, commit})-[:INSTANTIATES]->(:Module)     read from the Ibex RTL (scripts/export_rtl.py)
  (:Instruction)-[:IMPLEMENTED_IN]->(:Module)                         my annotation, see IMPLEMENTED_IN below

Blast radius of a change in module M, in this repo's definition: a change in M alters what every module above
it sees, so the bugs to re-check are those whose instruction lives under any of M's parents (up to `up` levels
above M), nearest first. `hops` counts the levels up to the shared parent plus the levels back down. It is a
structural estimate from the instantiation tree, not signal-level data flow.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

DEFAULT_UP = 1
MAX_DEPTH = 8

# Which Ibex block executes each instruction. This is an annotation: my reading of Ibex's datapath (the ALU also
# does branch compares and jump/auipc adds), not something the parser extracts. Change it here to change the graph.
IMPLEMENTED_IN = {
    "ibex_alu": "lui auipc jal jalr beq bne blt bge bltu bgeu addi slti sltiu xori ori andi slli srli srai "
                "add sub sll slt sltu xor srl sra or and",
    "ibex_multdiv_fast": "mul mulh mulhsu mulhu div divu rem remu",
    "ibex_load_store_unit": "lb lh lw lbu lhu sb sh sw",
    "ibex_cs_registers": "csrrw csrrs csrrc csrrwi csrrsi csrrci",
    "ibex_controller": "ecall ebreak mret wfi fence",
}


def instruction_modules() -> list:
    return [{"m": m, "module": mod} for mod, names in IMPLEMENTED_IN.items() for m in names.split()]


def ingest_rtl(conn, root: Path) -> dict:
    """Load the hierarchy snapshot in `root` and link instructions to their modules. Idempotent."""
    doc = json.loads((Path(root) / "ibex_hierarchy.json").read_text(encoding="utf-8"))
    conn.execute("""UNWIND $ms AS m MERGE (x:Module {name: m.name})
                    SET x.file = m.file, x.repo = $repo, x.commit = $commit""",
                 {"ms": doc["modules"], "repo": doc["repo"], "commit": doc.get("commit")})
    edges = [{"p": p, "c": c} for p, c in doc["instantiates"]]
    conn.execute("""UNWIND $es AS e MATCH (a:Module {name: e.p}) MATCH (b:Module {name: e.c})
                    MERGE (a)-[:INSTANTIATES]->(b)""", {"es": edges})
    known = {m["name"] for m in doc["modules"]}
    links = [r for r in instruction_modules() if r["module"] in known]
    conn.execute("""UNWIND $ls AS l MERGE (i:Instruction {mnemonic: l.m})
                    WITH i, l MATCH (x:Module {name: l.module}) MERGE (i)-[:IMPLEMENTED_IN]->(x)""", {"ls": links})
    return {"modules": len(doc["modules"]), "instantiations": len(edges), "instruction_links": len(links)}


def resolve(conn, target: str) -> dict:
    """A module name, a bug signature (prefix of at least 4 characters) or an instruction mnemonic -> its module."""
    t = (target or "").strip().lower()
    if not t:
        raise ValueError("give a module, a signature prefix or a mnemonic")
    if list(conn.execute("MATCH (m:Module {name: $t}) RETURN m.name AS n", {"t": t})):
        return {"module": t, "signature": None, "instr": None}
    if len(t) >= 4:
        sigs = list(conn.execute(
            """MATCH (s:Signature)-[:ON]->(i:Instruction)-[:IMPLEMENTED_IN]->(m:Module) WHERE s.id STARTS WITH $t
               RETURN s.id AS sig, i.mnemonic AS instr, m.name AS module""", {"t": t}))
        if len(sigs) > 1:
            raise ValueError(f"{t!r} matches {len(sigs)} signatures; give more characters")
        if sigs:
            return {"module": sigs[0]["module"], "signature": sigs[0]["sig"], "instr": sigs[0]["instr"]}
    rows = list(conn.execute(
        "MATCH (i:Instruction {mnemonic: $t})-[:IMPLEMENTED_IN]->(m:Module) RETURN i.mnemonic AS instr, m.name AS module",
        {"t": t}))
    if rows:
        return {"module": rows[0]["module"], "signature": None, "instr": rows[0]["instr"]}
    raise ValueError(f"{target!r} is not a module, a known signature or a mapped instruction")


def _nearest(rows: list) -> list:
    best: dict = {}
    for r in rows:
        cur = best.get(r["signature"])
        if cur is None or (r["hops"], r["module"], r["via"]) < (cur["hops"], cur["module"], cur["via"]):
            best[r["signature"]] = r
    return sorted(best.values(), key=lambda r: (r["hops"], r["signature"]))


def blast(conn, target: str, up: int = DEFAULT_UP, repro: bool = False) -> dict:
    """What a change to `target` can touch: the modules above it, and the bugs to re-check, nearest first."""
    up = max(0, min(int(up), MAX_DEPTH))
    r = resolve(conn, target)
    m0 = r["module"]
    above = list(conn.execute(
        f"""MATCH p=(a:Module)-[:INSTANTIATES*1..{MAX_DEPTH}]->(m:Module {{name: $m}})
            RETURN a.name AS module, min(length(p)) AS hops ORDER BY hops, module""", {"m": m0}))
    rows = list(conn.execute(
        f"""MATCH p1=(a:Module)-[:INSTANTIATES*0..{up}]->(m:Module {{name: $m}})
            MATCH p2=(a)-[:INSTANTIATES*0..{MAX_DEPTH}]->(c:Module)
            MATCH (c)<-[:IMPLEMENTED_IN]-(:Instruction)<-[:ON]-(s:Signature)
            RETURN s.id AS signature, c.name AS module, a.name AS via, length(p1) + length(p2) AS hops""", {"m": m0}))
    bugs = _nearest(rows)
    ids = [b["signature"] for b in bugs]
    facts = {f["signature"]: f for f in conn.execute(
        """MATCH (s:Signature)-[:ON]->(i:Instruction) WHERE s.id IN $ids
           OPTIONAL MATCH (s)<-[:INSTANCE_OF]-(x:Mismatch) OPTIONAL MATCH (s)-[:TRACKED_BY]->(t:Issue)
           RETURN s.id AS signature, i.mnemonic AS instr, count(DISTINCT x) AS hits,
                  collect(DISTINCT t.ref) AS issues, collect(DISTINCT t.state) AS states""", {"ids": ids})}
    from . import queries
    back = {x["signature"] for x in queries.run(conn, "returned")}
    stuck = {x["signature"] for x in queries.run(conn, "unverified")}
    last: dict = {}
    if repro:
        for x in conn.execute(
                """MATCH (s:Signature)<-[:INSTANCE_OF]-(x:Mismatch)<-[:FOUND]-(:Report)<-[:HAS_REPORT]-(r:Run)
                   WHERE s.id IN $ids RETURN s.id AS signature, r.sort_key AS k, x.repro_cmd AS cmd
                   ORDER BY k DESC""", {"ids": ids}):
            last.setdefault(x["signature"], x["cmd"])
    out = []
    for b in bugs:
        f = facts.get(b["signature"], {})
        status = ("returned after its issue closed" if b["signature"] in back else
                  "closed but still failing" if b["signature"] in stuck else
                  "no issue" if not f.get("issues") else "tracked")
        row = {"signature": b["signature"], "instr": f.get("instr"), "module": b["module"], "via": b["via"],
               "hops": b["hops"], "hits": f.get("hits", 0), "status": status, "issues": f.get("issues", [])}
        if repro:
            row["repro"] = last.get(b["signature"])
        out.append(row)
    return {"target": target, "signature": r["signature"], "instr": r["instr"], "module": m0, "up": up,
            "modules_above": above, "recheck": out}
