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
    nl = [r["n"] for r in nights]
    for r in rows:
        r["reopened"] = r["closed_night"] is not None and any(hits.get((r["id"], n)) for n in nl if n > r["closed_night"])
    rows.sort(key=lambda r: (0 if r["reopened"] else 1 if not r["tracked"] else 2, r["m"]))  # headline rows in front
    return {"nights": [r["n"] for r in nights], "rows": rows, "hits": hits}


def color(row, night):
    if row["closed_night"] is not None and night > row["closed_night"]:
        return RED
    return "#b4bcc6" if row["tracked"] else ORANGE


def render(d: dict, out: Path, frames: int = 168, hold: int = 30) -> None:
    import io
    import math
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from PIL import Image

    nights, rows, hits = d["nights"], d["rows"], d["hits"]
    zmax = max(list(hits.values()) + [1])
    per_night, grow = 6, 10          # frames between nights, frames one night takes to rise
    ease = lambda x: 1 - (1 - min(1.0, max(0.0, x))) ** 3
    n_orange = sum(1 for r in rows if not r["tracked"])
    n_red = sum(1 for r in rows if any(r["closed_night"] is not None and n > r["closed_night"] and hits.get((r["id"], n)) for n in nights))
    raw = []
    for f in range(frames):
        fig = plt.figure(figsize=(10, 6.6), dpi=96)
        ax = fig.add_axes([0.0, 0.1, 1.0, 0.78], projection="3d")
        xs, ys, zs, cs = [], [], [], []
        for yi, r in enumerate(rows):
            for xi, n in enumerate(nights):
                k = hits.get((r["id"], n), 0)
                h = k * ease((f - per_night * xi) / grow)
                if k and h > 0.02:
                    xs.append(xi); ys.append(yi); zs.append(h); cs.append(color(r, n))
        if xs:
            ax.bar3d([x - 0.4 for x in xs], [y - 0.4 for y in ys], [0] * len(xs), 0.8, 0.8, zs,
                     color=cs, edgecolor="white", linewidth=0.5, shade=True)
        ax.set_xlim(-0.6, len(nights) - 0.4); ax.set_ylim(-0.6, len(rows) - 0.4); ax.set_zlim(0, zmax * 1.05)
        ax.set_box_aspect((1.7, 1.15, 0.8))
        ax.set_xticks(range(len(nights))); ax.set_xticklabels([str(n) for n in nights], fontsize=9, color=MUTED)
        ax.set_yticks(range(len(rows))); ax.set_yticklabels([r["m"] for r in rows], fontsize=9, color=INK)
        ax.tick_params(axis="z", labelsize=9, colors=MUTED)
        ax.set_xlabel("night", fontsize=10, color=INK, labelpad=4)
        ax.set_ylabel("bug (instruction)", fontsize=10, color=INK, labelpad=10)
        ax.set_zlabel("mismatches", fontsize=10, color=INK)
        for pn in (ax.xaxis, ax.yaxis, ax.zaxis):
            pn.pane.set_facecolor((1, 1, 1, 0)); pn.pane.set_edgecolor("#d9d9d9")
        ax.grid(True)
        t = f / (frames - 1)
        ax.view_init(elev=28 - 4 * math.sin(math.pi * t), azim=-74 + 46 * (0.5 - 0.5 * math.cos(math.pi * t)))
        shown = min(len(nights), f // per_night + 1)
        fig.text(0.5, 0.955, "12 nights of RISC-V verification, as the graph sees it", ha="center", fontsize=14, color=INK, fontweight="bold")
        fig.text(0.5, 0.915, f"night {nights[shown - 1]} of {nights[-1]}", ha="center", fontsize=10.5, color=MUTED)
        fig.legend(handles=[Patch(color="#b4bcc6", label="has an issue"), Patch(color=ORANGE, label=f"no issue yet ({n_orange} bugs)"),
                            Patch(color=RED, label=f"failing after its issue was closed ({n_red} bugs)")],
                   loc="lower center", ncol=3, fontsize=10, frameon=False, bbox_to_anchor=(0.5, 0.02))
        buf = io.BytesIO(); fig.savefig(buf, format="png", facecolor="white"); plt.close(fig)
        raw.append(Image.open(io.BytesIO(buf.getvalue())).convert("RGB"))
    # one shared palette for every frame, so colours do not flicker
    sample = raw[:: max(1, len(raw) // 12)] + [raw[-1]]
    w, h = raw[0].size
    sheet = Image.new("RGB", (w, h * len(sample)))
    for i, im in enumerate(sample):
        sheet.paste(im, (0, i * h))
    pal = sheet.quantize(colors=96, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    imgs = [im.quantize(palette=pal, dither=Image.Dither.NONE) for im in raw]
    durations = [40] * (frames - 1) + [40 * hold + 1500]
    imgs[0].save(out, save_all=True, append_images=imgs[1:], duration=durations, loop=0, optimize=False, disposal=1)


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
