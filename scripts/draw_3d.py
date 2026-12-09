"""Render the whole campaign as a rotating 3D grid, from the store.

  python scripts/draw_3d.py --store store/campaign.rl --out docs/graph_3d.gif

Floor: one row per bug (signature), one column per night. Height: how many mismatches that bug caused that
night. Colour: grey = tracked by an issue, orange = no issue, red = still firing after its issue was closed.
Every number is read from the store.  Needs: pip install -e ".[eval]"  (matplotlib, pillow)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from avagraph import store  # noqa: E402

INK, MUTED = "#1f1f1f", "#6b6b6b"
BLUE, ORANGE, RED = "#257de0", "#f47230", "#d62839"


def collect(conn) -> dict:
    q = lambda cy: list(conn.execute(cy))
    nights = q("MATCH (r:Run) WHERE r.night IS NOT NULL RETURN DISTINCT r.night AS n, r.sort_key AS d ORDER BY n")
    sigs = q("""MATCH (s:Signature) OPTIONAL MATCH (s)-[:TRACKED_BY]->(i:Issue)
                RETURN s.id AS id, s.mnemonic AS m, i.state AS st, i.closed_at AS closed""")
    hits: dict = {}
    for r in q("""MATCH (s:Signature)<-[:INSTANCE_OF]-(x:Mismatch)<-[:FOUND]-(:Report)<-[:HAS_REPORT]-(r:Run)
                  WHERE r.night IS NOT NULL RETURN s.id AS id, r.night AS n, count(x) AS k"""):
        hits[(r["id"], r["n"])] = r["k"]
    rows = []
    for s in sigs:
        closed_night = None
        if s["closed"]:
            before = [r["n"] for r in nights if r["d"] <= s["closed"]]
            closed_night = max(before) if before else 0
        rows.append({"id": s["id"], "m": s["m"], "tracked": s["st"] is not None, "closed_night": closed_night})
    rows.sort(key=lambda r: (r["tracked"], r["m"]))
    return {"nights": [r["n"] for r in nights], "rows": rows, "hits": hits}


def color(row, night):
    if row["closed_night"] is not None and night > row["closed_night"]:
        return RED
    return "#b4bcc6" if row["tracked"] else ORANGE


def render(d: dict, out: Path, frames: int = 84) -> None:
    import io
    import math
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from PIL import Image

    nights, rows = d["nights"], d["rows"]
    reveal_frames = 2 * len(nights)
    imgs = []
    for f in range(frames):
        shown = min(len(nights), f // 2 + 1)
        fig = plt.figure(figsize=(8, 5.4), dpi=90)
        ax = fig.add_subplot(111, projection="3d")
        xs, ys, zs, cs = [], [], [], []
        for yi, r in enumerate(rows):
            for xi, n in enumerate(nights[:shown]):
                k = d["hits"].get((r["id"], n), 0)
                if k:
                    xs.append(xi); ys.append(yi); zs.append(k); cs.append(color(r, n))
        if xs:
            ax.bar3d([x - 0.35 for x in xs], [y - 0.35 for y in ys], [0] * len(xs), 0.7, 0.7, zs,
                     color=cs, edgecolor="white", linewidth=0.4, shade=True)
        zmax = max(list(d["hits"].values()) + [1])
        ax.set_xlim(-0.5, len(nights) - 0.5); ax.set_ylim(-0.5, len(rows) - 0.5); ax.set_zlim(0, zmax * 1.05)
        ax.set_xticks(range(0, len(nights), 2)); ax.set_xticklabels([str(nights[i]) for i in range(0, len(nights), 2)], fontsize=7, color=MUTED)
        ax.set_yticks(range(len(rows))); ax.set_yticklabels([r["m"] for r in rows], fontsize=7, color=MUTED)
        ax.tick_params(axis="z", labelsize=7, colors=MUTED)
        ax.set_xlabel("night", fontsize=8, color=MUTED, labelpad=2); ax.set_ylabel("bug (instruction)", fontsize=8, color=MUTED, labelpad=8)
        ax.set_zlabel("mismatches", fontsize=8, color=MUTED)
        for p in (ax.xaxis, ax.yaxis, ax.zaxis):
            p.pane.set_facecolor((1, 1, 1, 0)); p.pane.set_edgecolor("#dddddd")
        ax.grid(True)
        t = max(0, f - reveal_frames) / max(1, frames - reveal_frames)
        ax.view_init(elev=27, azim=-68 + 42 * math.sin(math.pi * 2 * t) * 0.5 + 21 * (1 - math.cos(math.pi * 2 * t)) * 0.5)
        fig.suptitle("12 nights of RISC-V verification, as the graph sees it", fontsize=11, color=INK, fontweight="bold", y=0.97)
        fig.legend(handles=[Patch(color="#b4bcc6", label="tracked by an issue"), Patch(color=ORANGE, label="no issue yet"),
                            Patch(color=RED, label="still failing after its issue was closed")],
                   loc="lower center", ncol=3, fontsize=8, frameon=False)
        fig.text(0.5, 0.075, f"night {nights[shown - 1]} of {nights[-1]}", ha="center", fontsize=8, color=MUTED)
        buf = io.BytesIO(); fig.savefig(buf, format="png", facecolor="white"); plt.close(fig)
        imgs.append(Image.open(io.BytesIO(buf.getvalue())).convert("RGB").quantize(64))
    durations = [90] * (frames - 1) + [1500]
    imgs[0].save(out, save_all=True, append_images=imgs[1:], duration=durations, loop=0, optimize=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", default="store/campaign.rl")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "graph_3d.gif")
    a = ap.parse_args(argv)
    conn = store.connect(a.store)
    try:
        d = collect(conn)
    finally:
        conn.close()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    render(d, a.out)
    print(f"wrote {a.out} ({a.out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
