"""Fault-injection campaign on AVA's real Ibex vs Spike traces.

  python scripts/campaign.py --ava ../ai-chip-design-platform --out fixtures/campaign

Starts from the four real Ibex/Spike trace pairs in fixtures/ibex, injects known
faults into the Ibex (RTL) side, and runs every result through AVA's own
AGENT_D comparator, unchanged. Twelve nights x 4 programs x 8 configurations
gives 384 runs. Faults are intermittent (each fires with its own probability),
start and stop on given nights, and some come back after a fix.

Everything an evaluator needs is written beside the runs:
  truth.json      every fault, the runs it fired in, and what AGENT_D reported
  github/         an issue/PR snapshot in export_github.py's format
The truth comes from this script's own record of what it injected, never from
the graph, so answers from the graph can be scored against it.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import tarfile
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from avagraph.model import signature  # noqa: E402

NIGHTS, CONFIGS, SEED = 12, 8, 20261204
PROGRAMS = ["arith_branch", "csr", "loadstore", "muldiv"]
HALT = {"reason": "halt_write", "addr": "0x00020008"}
REPO = "ava-campaign/core"

# id, program, mnemonic, occurrence, kind, arg, probability, nights active (1-based, inclusive ranges)
# kind: rd_val (xor arg into the written register), rd_idx (write the next register),
#       mem_val (xor arg into store data), mem_addr (add arg to store address),
#       pc_after (the instruction after this one lands arg bytes off: a wrong branch target)
FAULTS = [
    ("F01", "muldiv", "mul", 0, "rd_val", 0x1, 0.9, [(1, 12)]),
    ("F02", "muldiv", "mulh", 0, "rd_val", 0x80000000, 0.6, [(2, 4), (10, 12)]),
    ("F03", "muldiv", "divu", 0, "rd_idx", 1, 0.5, [(3, 7)]),
    ("F04", "loadstore", "lw", 0, "rd_val", 0x100, 0.7, [(1, 8)]),
    ("F05", "loadstore", "sb", 0, "mem_val", 0xff, 0.4, [(4, 12)]),
    ("F06", "loadstore", "sh", 0, "mem_addr", 2, 0.3, [(6, 9)]),
    ("F07", "arith_branch", "bne", 0, "pc_after", 8, 0.5, [(2, 12)]),
    ("F08", "arith_branch", "sra", 0, "rd_val", 0x80000000, 0.8, [(12, 12)]),
    ("F09", "csr", "csrrs", 0, "rd_val", 0x4, 0.5, [(5, 11)]),
    ("F10", "muldiv", "mul", 1, "rd_val", 0xffff0000, 0.3, [(7, 12)]),   # same signature as F01
    ("F11", "arith_branch", "addi", 3, "rd_val", 0x10, 0.05, [(1, 12)]),  # rare
]

# issue number, fault it tracks (its signature goes in the text), state, closed on night
ISSUES = [(1, "F01", "open", None), (2, "F03", "closed", 8), (3, "F04", "closed", 9),
          (4, "F05", "closed", 8), (5, "F07", "open", None), (6, "F02", "closed", 5)]



def _day(n: int) -> str:
    """Calendar date of night/day n (night 1 = 2026-11-20); rolls over month ends."""
    import datetime
    return (datetime.date(2026, 11, 19) + datetime.timedelta(days=n)).isoformat()

def active(f, night: int) -> bool:
    return any(a <= night <= b for a, b in f[7])


def mutate(recs: list, f):
    """Apply fault f to the RTL records in place. Returns the seq of the record
    that now differs from Spike, or None if the target is absent."""
    _, _, mn, occ, kind, arg, _, _ = f
    hits = [n for n, r in enumerate(recs[:-1]) if "_header" not in r
            and (r.get("disasm") or "").split(" ")[0] == mn]
    if len(hits) <= occ:
        return None
    n = hits[occ]
    r = recs[n]
    if kind in ("rd_val", "rd_idx"):
        if not r.get("regs"):
            return None
        k, v = next(iter(r["regs"].items()))
        if kind == "rd_val":
            r["regs"][k] = f"0x{(int(v, 16) ^ arg) & 0xffffffff:08x}"
        else:
            r["regs"] = {f"x{int(k[1:]) % 31 + arg}": v}
    elif kind in ("mem_val", "mem_addr"):
        w = (r.get("mem_writes") or [None])[0]
        if not w:
            return None
        key = "data" if kind == "mem_val" else "addr"
        old = int(w[key], 16)
        w[key] = f"0x{((old ^ arg) if kind == 'mem_val' else old + arg) & 0xffffffff:08x}"
    elif kind == "pc_after":
        nxt = recs[n + 1]
        nxt["pc"] = f"0x{int(nxt['pc'], 16) + arg:08x}"
        return nxt["seq"]
    return r["seq"]


def one_run(job):
    ava_cli, base, night, prog, cfg, out = job
    run_dir = Path(out) / "runs" / f"night-{night:02d}" / f"{prog}-c{cfg}"
    run_dir.mkdir(parents=True, exist_ok=True)
    recs = [json.loads(x) for x in (Path(base) / f"ibex-{prog}" / "rtl.jsonl").read_text().splitlines()]
    fired = []
    for f in FAULTS:
        if f[1] != prog or not active(f, night):
            continue
        rng = random.Random(f"{SEED}:{f[0]}:{night}:{prog}:{cfg}")
        if rng.random() < f[6]:
            seq = mutate(recs, f)
            if seq is not None:
                fired.append({"fault": f[0], "seq": seq})
    (run_dir / "rtl.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    iss = (Path(base) / f"ibex-{prog}" / "iss.commitlog.jsonl").read_text()
    (run_dir / "iss.commitlog.jsonl").write_text(iss)
    rc = subprocess.run([sys.executable, ava_cli, "rtl.jsonl", "iss.commitlog.jsonl", "--all",
                         "--max-mismatches", "0", "--quiet", "--rtl-ended", json.dumps(HALT),
                         "--seed", str(cfg), "--bug-report", "bug_report.json"],
                        cwd=run_dir, capture_output=True).returncode
    run_id = f"n{night:02d}-{prog}-c{cfg}"
    (run_dir / "run_manifest.json").write_text(json.dumps({
        "run_id": run_id, "source": "fault-campaign", "night": night,
        "started_at": f"{_day(night)}T02:00:00Z", "program": prog, "config": cfg,
    }, indent=1) + "\n")
    rep = json.loads((run_dir / "bug_report.json").read_text())
    by_seq = {x["seq"]: x["fault"] for x in fired}
    seen = []
    for m in rep["mismatches"]:
        e = m.get("rtl_entry") or {}
        seen.append({"type": m.get("mismatch_type"), "field": m.get("differing_field"),
                     "mnemonic": (e.get("disasm") or "").split(" ")[0], "step": m.get("step"),
                     "fault": by_seq.get(m.get("step"))})   # AGENT_D's step is the record's seq
    return {"run": run_id, "dir": run_dir.relative_to(out).as_posix(), "night": night,
            "program": prog, "fired": fired, "reported": seen, "status": rep["status"], "exit": rc}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ava", type=Path, required=True)
    ap.add_argument("--base", type=Path, default=ROOT / "fixtures" / "ibex")
    ap.add_argument("--out", type=Path, default=ROOT / "fixtures" / "campaign")
    ap.add_argument("--configs", type=int, default=CONFIGS, help="runs per program per night")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args(argv)
    cli = str((a.ava / "AGENT_D" / "compare_commitlogs.py").resolve())
    out = a.out.resolve()
    jobs = [(cli, str(a.base.resolve()), n, p, c, str(out))
            for n in range(1, NIGHTS + 1) for p in PROGRAMS for c in range(a.configs)]
    with ProcessPoolExecutor(a.workers) as ex:
        runs = list(ex.map(one_run, jobs, chunksize=4))

    # what each fault turned into, as AGENT_D reported it at the record it changed
    faults = []
    for f in FAULTS:
        got = [(m["type"], m["field"], m["mnemonic"]) for r in runs for m in r["reported"] if m["fault"] == f[0]]
        rep = max(set(got), key=got.count) if got else None
        faults.append({"id": f[0], "program": f[1], "injected_on": f[2], "occurrence": f[3], "kind": f[4],
                       "probability": f[6], "nights": f[7],
                       "reported_as": list(rep) if rep else None,
                       "signature": signature(*rep) if rep else None,
                       "runs": [r["run"] for r in runs if f[0] in {x["fault"] for x in r["fired"]}]})
    sig_of = {f["id"]: f["signature"] for f in faults}
    truth = {"seed": SEED, "nights": NIGHTS, "configs": a.configs, "programs": PROGRAMS,
             "repo": REPO, "faults": faults,
             "issues": [{"ref": f"{REPO}#{n}", "fault": fid, "signature": sig_of[fid], "state": st,
                         "closed_night": cn} for n, fid, st, cn in ISSUES],
             "runs": runs}
    (out / "truth.json").write_text(json.dumps(truth, indent=1) + "\n")

    # issue/PR snapshot in export_github.py's format; each issue names its signature
    items, commits = [], []
    for n, fid, st, cn in ISSUES:
        f = next(x for x in faults if x["id"] == fid)
        items.append({"number": n, "kind": "issue", "state": st, "url": f"https://example.invalid/{REPO}/issues/{n}",
                      "title": f"{f['reported_as'][0]} on {f['reported_as'][2]} ({f['signature']})",
                      "created_at": "2026-11-20T09:00:00Z",
                      "closed_at": f"{_day(cn)}T18:00:00Z" if cn else None,
                      "closes": [], "hex12": [f["signature"]]})
        if st == "closed":
            pr = 100 + n
            items.append({"number": pr, "kind": "pr", "state": "closed", "url": f"https://example.invalid/{REPO}/pull/{pr}",
                          "title": f"Fix {f['injected_on']} ({fid})", "created_at": "2026-11-20T10:00:00Z",
                          "closed_at": f"{_day(cn)}T18:00:00Z", "merged_at": f"{_day(cn)}T18:00:00Z",
                          "closes": [n], "hex12": []})
            commits.append({"sha": f"{n:040x}", "date": f"{_day(cn)}T17:00:00+00:00",
                            "subject": f"Fix {f['injected_on']} (#{n})", "refs": [n], "merges_pr": None})
            commits.append({"sha": f"{pr:040x}", "date": f"{_day(cn)}T18:00:00+00:00",
                            "subject": f"Merge pull request #{pr}", "refs": [pr], "merges_pr": pr})
    gh = out / "github"
    gh.mkdir(exist_ok=True)
    (gh / "items.json").write_text(json.dumps({"repo": REPO, "items": items}, indent=1) + "\n")
    (gh / "commits.json").write_text(json.dumps({"repo": REPO, "commits": commits}, indent=1) + "\n")

    with tarfile.open(out / "runs.tar.gz", "w:gz") as tf:   # committed; runs/ itself is not
        for path in sorted((out / "runs").rglob("*")):
            ti = tf.gettarinfo(str(path), path.relative_to(out).as_posix())
            ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = 0, 0, 0, "", ""
            if path.is_file():
                with open(path, "rb") as fh:
                    tf.addfile(ti, fh)
            else:
                tf.addfile(ti)
    fired = sum(len(r["fired"]) for r in runs)
    unattributed = sum(1 for r in runs for m in r["reported"] if m["fault"] is None)
    print(f"{len(runs)} runs, {fired} fault firings, "
          f"{sum(1 for r in runs if r['status'] == 'failed')} failing runs, "
          f"{unattributed} mismatches not traced to a fault -> {out}")
    for f in faults:
        print(f"  {f['id']} {f['injected_on']:6} {f['kind']:8} -> {f['reported_as']} {f['signature']} in {len(f['runs'])} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
