"""Draw one bug and everything the graph connects to it, from the store.

  python scripts/draw_bug.py --store store/campaign.rl --sig 144eab --out docs/bug_graph.png

Top: the nodes and edges around the bug's signature (instruction, corruption pattern, issue, the PR that
closed it, commits that mention the issue). Bottom: the nights it was reported, against the night its issue
was closed. Every label is read from the store.  Needs: pip install -e ".[eval]"  (matplotlib)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from avagraph import store  # noqa: E402

INK, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"
BLUE, ORANGE = "#257de0", "#f47230"


def collect(conn, prefix: str) -> dict:
    q = lambda cy, **p: list(conn.execute(cy, p))
    sig = q("MATCH (s:Signature) WHERE s.id STARTS WITH $p RETURN s.id AS id, s.type AS type, s.field AS field, s.mnemonic AS instr", p=prefix)
    if len(sig) != 1:
        raise SystemExit(f"{prefix!r} matches {len(sig)} signatures; give a unique prefix")
    s = sig[0]
    masks = [r["m"] for r in q("MATCH (:Signature {id: $i})<-[:REFINES]-(f:Fingerprint) RETURN f.mask AS m ORDER BY m", i=s["id"])]
    issue = q("""MATCH (:Signature {id: $i})-[:TRACKED_BY]->(i:Issue)
                 OPTIONAL MATCH (p:PR)-[:CLOSES]->(i)
                 OPTIONAL MATCH (c:Commit)-[:REFERENCES]->(i)
                 RETURN i.ref AS ref, i.state AS state, i.closed_at AS closed,
                        collect(DISTINCT p.ref) AS prs, count(DISTINCT c) AS commits""", i=s["id"])
    hits = {r["n"]: r["k"] for r in q(
        """MATCH (:Signature {id: $i})<-[:INSTANCE_OF]-(x:Mismatch)<-[:FOUND]-(:Report)<-[:HAS_REPORT]-(r:Run)
           RETURN r.night AS n, count(x) AS k""", i=s["id"])}
    nights = q("MATCH (r:Run) WHERE r.night IS NOT NULL RETURN DISTINCT r.night AS n, r.sort_key AS d ORDER BY n")
    closed_night = None
    if issue and issue[0]["closed"]:
        before = [r["n"] for r in nights if r["d"] <= issue[0]["closed"]]
        closed_night = max(before) if before else 0
    return {"sig": s, "masks": masks, "issue": issue[0] if issue else None, "hits": hits,
            "nights": [r["n"] for r in nights], "closed_night": closed_night}


def draw(d: dict, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch

    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    fig = plt.figure(figsize=(11, 6.6))
    top = fig.add_axes([0.02, 0.45, 0.96, 0.52])
    top.set_xlim(0, 100)
    top.set_ylim(0, 50)
    top.axis("off")

    def node(x, y, label, sub, color, w=17, h=9):
        top.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.4,rounding_size=1.2",
                                     fc="white", ec=color, lw=2))
        top.text(x, y + 1.6, label, ha="center", va="center", color=INK, fontsize=11, fontweight="bold")
        top.text(x, y - 2.0, sub, ha="center", va="center", color=MUTED, fontsize=9)

    def edge(a, b, label, rad=0.0, dy=1.6):
        top.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-|>", color=MUTED, lw=1.4,
                                                         shrinkA=2, shrinkB=2, connectionstyle=f"arc3,rad={rad}"))
        top.text((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + dy, label, ha="center", color=MUTED, fontsize=8.5,
                 bbox=dict(fc="white", ec="none", pad=0.6))

    s, iss = d["sig"], d["issue"]
    node(50, 25, f"Signature {s['id'][:6]}...", f"{s['type']} on {s['field']}", BLUE)
    node(15, 25, f"Instruction {s['instr']}", "the thing that breaks", MUTED)
    edge((41, 25), (23.8, 25), "ON")
    if d["masks"]:
        node(50, 6, "Fingerprint", " / ".join(d["masks"]), MUTED)
        edge((50, 11), (50, 20), "REFINES")
    if iss:
        node(85, 25, f"Issue {iss['ref'].split('/')[-1]}", f"{iss['state']}, tracks this bug", ORANGE)
        edge((58.5, 25), (76.4, 25), "TRACKED_BY")
        if iss["prs"]:
            node(85, 44, f"PR {iss['prs'][0].split('/')[-1]}", "merged, closes the issue", ORANGE)
            edge((85, 39.5), (85, 30), "CLOSES")
        node(85, 6, f"{iss['commits']} commit" + ("" if iss["commits"] == 1 else "s"), "mention the issue", MUTED)
        edge((85, 11), (85, 20), "REFERENCES")
    top.text(0, 49, "What the graph connects to one bug", color=INK, fontsize=12, fontweight="bold", va="top")

    ax = fig.add_axes([0.08, 0.1, 0.88, 0.28])
    ns = d["nights"]
    vals = [d["hits"].get(n, 0) for n in ns]
    ax.bar(ns, vals, width=0.62, color=BLUE, edgecolor="white", linewidth=1.5)
    for n, v in zip(ns, vals):
        if v:
            ax.annotate(str(v), (n, v), xytext=(0, 3), textcoords="offset points", ha="center", color=INK, fontsize=9)
    ax.set_xticks(ns)
    ax.set_xticklabels([str(n) for n in ns], color=MUTED)
    ax.set_xlabel("night", color=MUTED)
    ax.set_ylabel("mismatches", color=MUTED)
    ax.set_ylim(0, max(vals + [1]) * 1.35)
    ax.yaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    ax.spines["left"].set_color(MUTED)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(colors=MUTED)
    if d["closed_night"]:
        x = d["closed_night"] + 0.5
        ax.axvline(x, color=ORANGE, lw=2, ls="--")
        seen_after = [n for n in ns if n > d["closed_night"] and d["hits"].get(n)]
        note = f"issue closed after night {d['closed_night']}"
        if seen_after:
            note += f"; seen again on night {min(seen_after)}"
        ax.text(x + 0.15, ax.get_ylim()[1] * 0.93, note, color=ORANGE, fontsize=9.5, va="top")
    fig.savefig(out, dpi=160, facecolor="white")
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", default="store/campaign.rl")
    ap.add_argument("--sig", required=True, help="signature id or a unique prefix")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "bug_graph.png")
    a = ap.parse_args(argv)
    conn = store.connect(a.store)
    try:
        data = collect(conn, a.sig)
    finally:
        conn.close()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    draw(data, a.out)
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
