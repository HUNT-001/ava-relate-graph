"""The questions the graph answers, as named Cypher queries.

Each one is a question a verification engineer asks after a nightly run and
that a flat bug list cannot answer without a lot of manual cross-referencing.
"""
from __future__ import annotations

QUERIES = {
    "clusters": (
        "Which mismatches are the same bug? (grouped by root-cause signature)",
        """MATCH (s:Signature)<-[:INSTANCE_OF]-(x:Mismatch)<-[:FOUND]-(:Report)<-[:HAS_REPORT]-(r:Run)
           OPTIONAL MATCH (s)-[:TRACKED_BY]->(i:Issue)
           RETURN s.id AS signature, s.type AS type, s.field AS field, s.mnemonic AS instr,
                  count(DISTINCT x) AS hits, count(DISTINCT r) AS runs,
                  collect(DISTINCT r.id) AS run_ids, collect(DISTINCT i.ref) AS issues
           ORDER BY runs DESC, hits DESC, signature""",
    ),
    "untracked": (
        "Which recurring bugs have no issue yet?",
        """MATCH (s:Signature)<-[:INSTANCE_OF]-(x:Mismatch)
           WHERE NOT (s)-[:TRACKED_BY]->(:Issue)
           RETURN s.id AS signature, s.type AS type, s.mnemonic AS instr, count(x) AS hits
           ORDER BY hits DESC, signature""",
    ),
    "untested": (
        "Which reference instructions have no run ever executed?",
        """MATCH (i:Instruction) WHERE i.isa IS NOT NULL AND NOT (i)<-[:EXECUTED]-(:Run)
           RETURN i.mnemonic AS instr ORDER BY instr""",
    ),
    "blindspots": (
        "Which fields has a run never compared, because one side never reported them?",
        """MATCH (r:Run)-[:HAS_REPORT]->(:Report)-[e:NOT_COMPARED]->(f:Field)
           RETURN f.name AS field, e.side AS missing_on, count(DISTINCT r) AS runs,
                  collect(DISTINCT r.id) AS run_ids, collect(DISTINCT r.source) AS sources
           ORDER BY runs DESC, field""",
    ),
    "unverified": (
        "Which issues are closed while their bug still shows up in the latest run?",
        """MATCH (r:Run) WHERE r.source IS NULL OR r.source <> 'ibex-vs-spike'
           WITH max(r.sort_key) AS latest
           MATCH (i:Issue {state: 'closed'})<-[:TRACKED_BY]-(s:Signature)
                 <-[:INSTANCE_OF]-(:Mismatch)<-[:FOUND]-(:Report)<-[:HAS_REPORT]-(r:Run {sort_key: latest})
           WITH i, s, count(DISTINCT r) AS runs_in_latest
           OPTIONAL MATCH (p:PR)-[:CLOSES]->(i)
           RETURN i.ref AS issue, i.title AS title, i.closed_at AS closed, s.id AS signature,
                  s.mnemonic AS instr, runs_in_latest, collect(DISTINCT p.ref) AS closed_by
           ORDER BY issue""",
    ),
    "returned": (
        "Which bugs went away for at least one run date and then came back?",
        """MATCH (r:Run) WHERE r.source IS NULL OR r.source <> 'ibex-vs-spike'
           WITH collect(DISTINCT r.sort_key) AS dates
           MATCH (s:Signature)<-[:INSTANCE_OF]-(:Mismatch)<-[:FOUND]-(:Report)<-[:HAS_REPORT]-(r:Run)
           WITH s, dates, collect(DISTINCT r.sort_key) AS seen
           WITH s, seen, [d IN dates WHERE d > reduce(m = seen[0], x IN seen | CASE WHEN x < m THEN x ELSE m END)
                                     AND d < reduce(m = seen[0], x IN seen | CASE WHEN x > m THEN x ELSE m END)
                                     AND NOT d IN seen] AS gaps
           WHERE size(gaps) > 0
           RETURN s.id AS signature, s.type AS type, s.mnemonic AS instr,
                  size(seen) AS dates_seen, size(gaps) AS dates_missing
           ORDER BY dates_missing DESC, signature""",
    ),
    "issues": (
        "Which issues drew the most commits, and which PRs closed them?",
        """MATCH (i:Issue)<-[:REFERENCES]-(c:Commit)
           OPTIONAL MATCH (p:PR)-[:CLOSES]->(i)
           RETURN i.ref AS issue, i.state AS state, i.title AS title,
                  count(DISTINCT c) AS commits, collect(DISTINCT p.number) AS closed_by
           ORDER BY commits DESC, issue LIMIT 15""",
    ),
    "hotspots": (
        "Which instructions break most, relative to how often they run?",
        """MATCH (i:Instruction)
           OPTIONAL MATCH (i)<-[:ON]-(:Signature)<-[:INSTANCE_OF]-(x:Mismatch)
           WITH i, count(DISTINCT x) AS fails
           OPTIONAL MATCH (i)<-[e:EXECUTED]-(:Run)
           WITH i, fails, coalesce(sum(e.count), 0) AS executed
           WHERE fails > 0
           RETURN i.mnemonic AS instr, fails, executed
           ORDER BY fails DESC, executed ASC, instr""",
    ),
    "regressions": (
        "Which bugs appeared in the latest run but in no earlier run?",
        """MATCH (r:Run) WITH max(r.sort_key) AS latest
           MATCH (s:Signature)<-[:INSTANCE_OF]-(:Mismatch)<-[:FOUND]-(:Report)<-[:HAS_REPORT]-(r:Run)
           WITH s, latest, collect(DISTINCT r.sort_key) AS runs, collect(DISTINCT r.id) AS ids
           WHERE runs = [latest]
           RETURN s.id AS signature, s.type AS type, s.mnemonic AS instr""",
    ),
    "fixed": (
        "Which bugs were seen before but are gone from the latest run?",
        """MATCH (r:Run) WITH max(r.sort_key) AS latest
           MATCH (s:Signature)<-[:INSTANCE_OF]-(:Mismatch)<-[:FOUND]-(:Report)<-[:HAS_REPORT]-(r:Run)
           WITH s, latest, collect(DISTINCT r.sort_key) AS runs, collect(DISTINCT r.id) AS ids
           WHERE NOT latest IN runs
           RETURN s.id AS signature, s.type AS type, s.mnemonic AS instr, ids AS seen_in""",
    ),
}

DETAIL = """MATCH (s:Signature) WHERE s.id STARTS WITH $sig
            MATCH (s)<-[:INSTANCE_OF]-(x:Mismatch)<-[:FOUND]-(p:Report)<-[:HAS_REPORT]-(r:Run)
            OPTIONAL MATCH (x)-[:AT]->(pc:PC)
            RETURN r.id AS run, x.step AS step, pc.addr AS pc, x.rtl_value AS rtl,
                   x.iss_value AS iss, x.description AS description, x.repro_cmd AS repro,
                   p.path AS report
            ORDER BY run, step"""


def run(conn, name: str, params: dict | None = None):
    if name == "detail":
        return list(conn.execute(DETAIL, params or {}))
    return list(conn.execute(QUERIES[name][1], params or {}))
