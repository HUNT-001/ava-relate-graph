"""Read AVA comparator artefacts into plain records the store can write.

Inputs are what AVA already produces, unchanged:
  * bug_report.json from AGENT_D/compare_commitlogs.py (schema 3.x)
  * a commit log (JSONL, one retired instruction per line), for coverage

Nothing here talks to the database, so it is easy to test on its own.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator, List, Optional

from .isa import mnemonic


@dataclass
class MismatchRec:
    id: str
    run_id: str
    type: str
    severity: str
    step: int
    field: str
    pc: Optional[str]
    mnemonic: str
    rtl_value: Optional[str]
    iss_value: Optional[str]
    description: str
    repro_cmd: Optional[str]
    signature: str
    fingerprint: Optional[str] = None   # sha256(signature|mask)[:12]; None when the values are not hex numbers
    mask: Optional[str] = None          # rtl_value XOR iss_value, as hex


@dataclass
class ReportRec:
    path: str
    run_id: str
    status: str
    tool: str
    schema_version: str
    seed: Optional[int]
    rtl_sha256: Optional[str]
    iss_sha256: Optional[str]
    total_steps: int
    incomplete_reasons: List[str] = field(default_factory=list)
    mismatches: List[MismatchRec] = field(default_factory=list)


def corruption_mask(rtl, iss) -> Optional[str]:
    """Which bits differ between the RTL and ISS values, e.g. '0x80000000'. It splits two faults on the
    same instruction and field whose corruption differs. It only means something for faults that flip
    a fixed set of bits; an operand-dependent bug would give a different mask each time."""
    try:
        return f"0x{int(str(rtl), 16) ^ int(str(iss), 16):x}"
    except (TypeError, ValueError):
        return None


def signature(mtype: str, fld: str, mnem: str) -> str:
    """Root-cause key: the same kind of divergence on the same field of the
    same instruction is treated as one bug, wherever and whenever it shows."""
    raw = f"{mtype}|{fld}|{mnem}"
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def load_report(path: Path, run_id: str) -> ReportRec:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if "mismatches" not in d or "status" not in d:
        raise ValueError(f"{path}: not an AVA bug_report.json (no status/mismatches)")
    rep = ReportRec(
        path=str(path), run_id=run_id, status=d["status"], tool=d.get("tool", ""),
        schema_version=str(d.get("schema_version", "")), seed=d.get("seed"),
        rtl_sha256=d.get("rtl_sha256"), iss_sha256=d.get("iss_sha256"),
        total_steps=int((d.get("stats") or {}).get("total_steps", 0)),
        incomplete_reasons=list(d.get("incomplete_reasons") or []))
    for idx, m in enumerate(d["mismatches"]):
        entry = m.get("rtl_entry") or m.get("iss_entry") or {}
        mtype = m.get("mismatch_type") or m.get("type") or "UNKNOWN"
        fld = m.get("differing_field") or m.get("field") or "-"
        mnem = mnemonic(entry)
        step = int(m.get("step") or 0)
        rep.mismatches.append(MismatchRec(
            id=f"{run_id}:{Path(path).stem}:{step}:{mtype}:{idx}", run_id=run_id, type=mtype,
            severity=m.get("severity", ""), step=step, field=fld, pc=entry.get("pc"),
            mnemonic=mnem, rtl_value=m.get("rtl_value"), iss_value=m.get("iss_value"),
            description=m.get("description", ""), repro_cmd=m.get("repro_cmd"),
            signature=signature(mtype, fld, mnem)))
        mask = corruption_mask(m.get("rtl_value"), m.get("iss_value"))
        if mask:
            rec = rep.mismatches[-1]
            rec.mask = mask
            rec.fingerprint = hashlib.sha256(f"{rec.signature}|{mask}".encode()).hexdigest()[:12]
    return rep


def executed_counts(commitlog: Path) -> dict:
    """Mnemonic -> times retired, from a JSONL commit log (header lines skipped)."""
    counts: dict = {}
    with open(commitlog, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if "_header" in rec:
                continue
            m = mnemonic(rec)
            counts[m] = counts.get(m, 0) + 1
    return counts


def discover(root: Path) -> Iterator[tuple]:
    """Yield (run_id, [bug_report paths], [commit log paths]) per run directory.

    A run directory is any directory holding bug_report*.json; its name is the
    run id, which is how AVA names sim_runs/<run_id>/.
    """
    root = Path(root)
    dirs = sorted({p.parent for p in root.rglob("bug_report*.json")})
    for d in dirs:
        yield (d.name, sorted(d.glob("bug_report*.json")),
               sorted(d.glob("*commitlog*.jsonl")))


def flatten(reports: Iterable[ReportRec]) -> List[MismatchRec]:
    return [m for r in reports for m in r.mismatches]
