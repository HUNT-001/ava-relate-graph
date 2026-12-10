"""Read the module hierarchy out of a lowRISC/ibex checkout.

  git clone --depth 1 https://github.com/lowRISC/ibex /tmp/ibex
  python scripts/export_rtl.py /tmp/ibex            # writes fixtures/rtl/ibex_hierarchy.json

A module "instantiates" another when its body contains `other_module [#(...)] name (`. The parse is textual
(comments stripped, no elaboration), so instances inside generate blocks count even when a parameter turns
them off. The result is committed so the graph builds offline.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


def _strip(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def parse(rtl: Path) -> tuple[dict, list]:
    bodies, files = {}, {}
    for f in sorted(rtl.glob("*.sv")):
        text = _strip(f.read_text(encoding="utf-8", errors="replace"))
        for m in re.finditer(r"^\s*module\s+(\w+)", text, re.M):
            bodies[m.group(1)] = text[m.start():]
            files[m.group(1)] = f.name
    edges = set()
    pat = re.compile(r"^\s*(\w+)\s*(?:#\s*\(.*?\)\s*)?(\w+)\s*\(", re.M | re.S)
    for name, body in bodies.items():
        end = body.find("endmodule")
        for m in pat.finditer(body[: end if end > 0 else None]):
            if m.group(1) in bodies and m.group(1) != name:
                edges.add((name, m.group(1)))
    return files, sorted(edges)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ibex", type=Path, help="path to an ibex checkout")
    ap.add_argument("--out", type=Path, default=Path("fixtures/rtl/ibex_hierarchy.json"))
    a = ap.parse_args(argv)
    rtl = a.ibex / "rtl"
    if not rtl.is_dir():
        print(f"export_rtl: {rtl} not found", file=sys.stderr)
        return 2
    files, edges = parse(rtl)
    sha = subprocess.run(["git", "-C", str(a.ibex), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    doc = {"repo": "lowRISC/ibex", "commit": sha or None,
           "modules": [{"name": n, "file": files[n]} for n in sorted(files)],
           "instantiates": [list(e) for e in edges]}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(f"{len(files)} modules, {len(edges)} instantiations -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
