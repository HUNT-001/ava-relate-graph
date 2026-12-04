"""How the graph compares with scanning the JSON as the number of runs grows.

  python scripts/bench_scale.py --runs <campaign>/runs --configs 1,2,4,8,20

For each size it takes the campaign runs with config < k, then:
  * ingests them into a fresh Relate store (time, file size),
  * answers each question from the graph: open the store, query, close, as the
    CLI and the MCP server do (median of --repeat),
  * answers the same question with a plain Python scan of the JSON files, using
    the same parser and signature, and checks both answers agree,
  * counts the bytes each approach has to put in front of a reader: every file
    the scan opens, against the graph's JSON answer. An agent without the graph
    has to read the former; one with it reads the latter.
Writes results/scale.json and results/scale_*.png.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from avagraph import isa, queries, store  # noqa: E402
from avagraph.model import discover, executed_counts, load_report  # noqa: E402

QUESTIONS = ["clusters", "regressions", "fixed", "returned", "untested"]


def scan(root: Path, question: str):
    """Answer one question from the files alone. Returns (answer, bytes read)."""
    nbytes, runs = 0, []
    for _, reports, logs in discover(root):
        d = Path(reports[0]).parent
        mf = d / "run_manifest.json"
        m = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {}
        nbytes += mf.stat().st_size if mf.exists() else 0
        sigs = set()
        hits = 0
        if question != "untested":
            for rp in reports:
                nbytes += Path(rp).stat().st_size
                rep = load_report(Path(rp), m.get("run_id", d.name))
                sigs |= {x.signature for x in rep.mismatches}
                hits += len(rep.mismatches)
        executed = set()
        if question == "untested":
            for lp in logs:
                if "rtl" not in lp.name:
                    nbytes += lp.stat().st_size
                    executed |= set(executed_counts(lp))
        runs.append((m.get("started_at") or d.name, sigs, executed))
    if question == "untested":
        ex = set().union(*(r[2] for r in runs))
        return sorted(set(isa.REFERENCE["rv32im"]) - ex), nbytes
    seen: dict = {}
    for date, sigs, _ in runs:
        for s in sigs:
            seen.setdefault(s, []).append(date)
    latest = max(r[0] for r in runs)
    if question == "clusters":
        return {s: len(v) for s, v in seen.items()}, nbytes
    if question == "regressions":
        return sorted(s for s, v in seen.items() if set(v) == {latest}), nbytes
    if question == "fixed":
        return sorted(s for s, v in seen.items() if latest not in v), nbytes
    dates = sorted({r[0] for r in runs})
    out = []
    for s, v in seen.items():
        lo, hi, vs = min(v), max(v), set(v)
        if any(lo < d < hi and d not in vs for d in dates):
            out.append(s)
    return sorted(out), nbytes


def graph_answer(rows, question: str):
    if question == "clusters":
        return {r["signature"]: r["runs"] for r in rows}
    if question == "untested":
        return sorted(r["instr"] for r in rows)
    return sorted(r["signature"] for r in rows)


def timed(fn, repeat: int):
    ts, out = [], None
    for _ in range(repeat):
        t = time.perf_counter()
        out = fn()
        ts.append(time.perf_counter() - t)
    return out, statistics.median(ts)


def subset(src: Path, dst: Path, k: int) -> int:
    n = 0
    for d in sorted(src.glob("night-*/*")):
        m = re.search(r"-c(\d+)$", d.name)
        if m and int(m.group(1)) < k:
            shutil.copytree(d, dst / d.parent.name / d.name, ignore=shutil.ignore_patterns("rtl.jsonl"))
            n += 1
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=Path, required=True)
    ap.add_argument("--configs", default="1,2,4,8,20")
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--out", type=Path, default=ROOT / "results")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    points = []
    with tempfile.TemporaryDirectory() as tmp:
        for k in [int(x) for x in a.configs.split(",")]:
            root = Path(tmp) / f"k{k}"
            n = subset(a.runs, root, k)
            db = str(Path(tmp) / f"k{k}.rl")
            t = time.perf_counter()
            conn = store.connect(db)
            store.seed_reference(conn)
            store.ingest(conn, root, base=root)
            conn.close()
            ingest_s = time.perf_counter() - t
            pt = {"runs": n, "ingest_s": round(ingest_s, 3), "store_bytes": os.path.getsize(db), "questions": {}}
            for q in QUESTIONS:
                def ask():
                    c = store.connect(db)
                    try:
                        return queries.run(c, q)
                    finally:
                        c.close()
                rows, g_s = timed(ask, a.repeat)
                (ans, nbytes), s_s = timed(lambda: scan(root, q), a.repeat)
                agree = graph_answer(rows, q) == ans
                pt["questions"][q] = {"graph_ms": round(g_s * 1e3, 2), "scan_ms": round(s_s * 1e3, 2),
                                      "scan_bytes": nbytes,
                                      "graph_bytes": len(json.dumps(rows, default=str)), "agree": agree}
            points.append(pt)
            qs = pt["questions"]
            print(f"{n:5} runs  ingest {ingest_s:6.2f}s  store {pt['store_bytes'] / 1e6:5.2f} MB  "
                  + "  ".join(f"{q}: {v['graph_ms']:.0f}/{v['scan_ms']:.0f} ms {'ok' if v['agree'] else 'DIFF'}"
                              for q, v in qs.items()))
    (a.out / "scale.json").write_text(json.dumps(points, indent=1) + "\n", encoding="utf-8")
    plot(points, a.out)
    return 0 if all(v["agree"] for p in points for v in p["questions"].values()) else 1


def plot(points, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    blue, orange, ink, muted, grid = "#257de0", "#f47230", "#1f1f1f", "#6b6b6b", "#e6e6e6"
    plt.rcParams.update({"font.size": 11, "axes.edgecolor": muted, "axes.labelcolor": ink,
                         "xtick.color": muted, "ytick.color": muted, "axes.spines.top": False,
                         "axes.spines.right": False})
    xs = [p["runs"] for p in points]
    q = "clusters"

    def lines(ax, key_g, key_s, ylabel, title, fmt, tick):
        from matplotlib.ticker import FuncFormatter
        g = [p["questions"][q][key_g] for p in points]
        s = [p["questions"][q][key_s] for p in points]
        for ys, color, name in ((s, orange, "JSON scan"), (g, blue, "Relate graph")):
            ax.plot(xs, ys, color=color, lw=2, marker="o", ms=8, markeredgecolor="white", markeredgewidth=2)
            ax.annotate(f"{name}\n{fmt(ys[-1])}", (xs[-1], ys[-1]), xytext=(10, 0), textcoords="offset points",
                        ha="left", va="center", color=ink, fontsize=10)
        ax.set_xscale("log"); ax.set_yscale("log")
        ax.set_xlim(xs[0] / 1.3, xs[-1] * 3.2)
        lo, hi = min(g + s), max(g + s)
        ax.set_ylim(lo / 2, hi * 2)
        ax.set_xticks(xs); ax.set_xticklabels([str(x) for x in xs]); ax.minorticks_off()
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: tick(v)))
        ax.grid(True, axis="y", color=grid, lw=1); ax.set_axisbelow(True)
        ax.set_xlabel("runs in the store"); ax.set_ylabel(ylabel)
        ax.set_title(title, loc="left", color=ink, fontsize=12, pad=12)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    lines(axes[0], "graph_ms", "scan_ms", "milliseconds, median",
          "Time to answer \"which mismatches are the same bug?\"",
          lambda v: f"{v:,.0f} ms", lambda v: f"{v:g}")
    lines(axes[1], "graph_bytes", "scan_bytes", "kilobytes a reader takes in",
          "What a reader has to take in to answer it",
          lambda v: f"{v / 1e3:,.0f} KB", lambda v: f"{v / 1e3:g}")
    fig.tight_layout()
    fig.savefig(out / "scale_clusters.png", dpi=160, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    sys.exit(main())
