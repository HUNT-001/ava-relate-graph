"""Turn AVA's recorded Ibex-vs-Spike traces into run directories avag can ingest.

  python scripts/import_ibex.py --ava ../ai-chip-design-platform --out fixtures/ibex

For each program in AVA's validation/ibex/fixtures this runs AVA's own tools,
unchanged: trace_to_commitlog.py (Ibex), spike_to_commitlog.py (Spike), the
program-end cut from validation/ibex/compare.py, then AGENT_D's
compare_commitlogs.py. AVA is only read; everything is written under --out.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(cmd, cwd=None) -> int:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True).returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ava", type=Path, required=True, help="AVA checkout (read only)")
    ap.add_argument("--out", type=Path, default=Path("fixtures/ibex"))
    a = ap.parse_args(argv)

    ava = a.ava.resolve()
    val = ava / "validation" / "ibex"
    fx = val / "fixtures"
    if not fx.is_dir():
        print(f"import_ibex: {fx} not found; is --ava an AVA checkout?", file=sys.stderr)
        return 2
    sys.path[:0] = [str(val), str(ava)]
    # AVA prints tool-availability notes and opens ava_verification.log in the working directory
    # on import, so import it from a scratch directory.
    here = os.getcwd()
    with tempfile.TemporaryDirectory() as scratch:
        os.chdir(scratch)
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                import compare as C
        finally:
            os.chdir(here)
    try:
        commit = subprocess.run(["git", "-C", str(ava), "rev-parse", "HEAD"],
                                capture_output=True, text=True).stdout.strip() or None
    except OSError:
        commit = None

    out = a.out.resolve()
    for ibex_log in sorted(fx.glob("*.ibex.log")):
        prog = ibex_log.name[: -len(".ibex.log")]
        spike_log, elf = fx / f"{prog}.spike.log", fx / f"{prog}.elf"
        d = out / f"ibex-{prog}"
        d.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="ibex-"))
        raw_rtl, raw_iss = tmp / "rtl.raw.jsonl", tmp / "iss.raw.jsonl"
        if run([sys.executable, str(val / "trace_to_commitlog.py"), str(ibex_log), "-o", str(raw_rtl)]) \
                or run([sys.executable, str(val / "spike_to_commitlog.py"), str(spike_log), str(elf), "-o", str(raw_iss)]):
            print(f"import_ibex: converting {prog} failed", file=sys.stderr)
            return 1
        rtl, iss, _, finding = C.cut(C.load(raw_rtl), C.load(raw_iss), C.IBEX_RTL_ENDED)
        # rtl.jsonl does not match *commitlog*, so only the ISS side counts as coverage
        for name, log in (("rtl.jsonl", rtl), ("iss.commitlog.jsonl", iss)):
            (d / name).write_text("".join(json.dumps(r) + "\n" for r in log), encoding="utf-8")
        rc = run([sys.executable, str(C.CLI), "rtl.jsonl", "iss.commitlog.jsonl", "--all",
                  "--max-mismatches", "0", "--quiet", "--rtl-ended", json.dumps(C.IBEX_RTL_ENDED),
                  "--bug-report", "bug_report.json"], cwd=d)
        rep = json.loads((d / "bug_report.json").read_text(encoding="utf-8"))
        (d / "run_manifest.json").write_text(json.dumps({
            "source": "ibex-vs-spike", "program": prog, "ava_commit": commit,
            "inputs": {"ibex_log": {"file": f"validation/ibex/fixtures/{ibex_log.name}", "sha256": sha(ibex_log)},
                       "spike_log": {"file": f"validation/ibex/fixtures/{spike_log.name}", "sha256": sha(spike_log)}},
            "program_end_finding": finding, "comparator_exit": rc,
        }, indent=2) + "\n", encoding="utf-8")
        print(f"{d.name}: {rep['status']}, {rep['stats']['total_steps']} steps, "
              f"{len(rep['mismatches'])} mismatches")
    return 0


if __name__ == "__main__":
    sys.exit(main())
