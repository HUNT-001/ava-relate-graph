"""A one-page morning brief from the graph: what changed, what is broken, what nobody is tracking."""
from __future__ import annotations

from . import queries

LIMIT = 8


def _table(rows, cols) -> list:
    out = ["| " + " | ".join(h for h, _ in cols) + " |", "|" + "---|" * len(cols)]
    for r in rows[:LIMIT]:
        out.append("| " + " | ".join(_cell(r.get(k)) for _, k in cols) + " |")
    if len(rows) > LIMIT:
        out.append(f"\n…and {len(rows) - LIMIT} more (`avag ask` lists them all)")
    return out


def _cell(v) -> str:
    if isinstance(v, list):
        return ", ".join(f"`{x}`" if len(str(x)) == 12 else str(x) for x in v) or "-"
    if isinstance(v, str) and len(v) == 12 and all(c in "0123456789abcdef" for c in v):
        return f"`{v}`"
    return "-" if v is None else str(v)


def build(conn) -> str:
    q = lambda name: queries.run(conn, name)
    one = lambda cy: list(conn.execute(cy))[0]
    totals = one("""MATCH (r:Run) WITH count(r) AS runs, max(r.sort_key) AS latest
                    OPTIONAL MATCH (s:Signature) WITH runs, latest, count(s) AS bugs
                    OPTIONAL MATCH (m:Mismatch) RETURN runs, latest, bugs, count(m) AS mismatches""")
    sections = [
        ("New in the latest run", "regressions",
         [("Bug", "signature"), ("Type", "type"), ("Instruction", "instr")]),
        ("Gone from the latest run", "fixed",
         [("Bug", "signature"), ("Type", "type"), ("Instruction", "instr")]),
        ("Closed, but still failing", "unverified",
         [("Issue", "issue"), ("Bug", "signature"), ("Instruction", "instr"), ("Runs affected", "runs_in_latest"),
          ("Closed by", "closed_by")]),
        ("Came back after its issue was closed", "returned",
         [("Issue", "issue"), ("Bug", "signature"), ("Instruction", "instr"), ("Nights absent", "dates_missing")]),
        ("Recurring, with no issue", "untracked",
         [("Bug", "signature"), ("Type", "type"), ("Instruction", "instr"), ("Hits", "hits")]),
        ("Never compared", "blindspots",
         [("Field", "field"), ("Missing on", "missing_on"), ("Runs", "runs")]),
    ]
    lines = ["# Verification brief", "",
             f"{totals['runs']} runs, {totals['mismatches']} mismatches, {totals['bugs']} distinct bugs; "
             f"latest run {totals['latest'] or 'n/a'}.", ""]
    for title, name, cols in sections:
        rows = q(name)
        lines += [f"## {title} ({len(rows)})", ""]
        lines += _table(rows, cols) if rows else ["Nothing."]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
