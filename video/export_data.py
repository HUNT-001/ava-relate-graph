"""Read the numbers the demo video draws from the store.   python video/export_data.py [--store store/campaign.rl]
Writes video/vd.json (the 12-night grid: bugs, nights, mismatch counts, issue state)."""
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from avagraph import store  # noqa: E402
import draw_3d  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument("--store", default=str(ROOT / "store" / "campaign.rl")); a = ap.parse_args()
conn = store.connect(a.store)
try:
    d = draw_3d.collect(conn)
finally:
    conn.close()
d["hits"] = [[k[0], k[1], v] for k, v in d["hits"].items()]
(Path(__file__).parent / "vd.json").write_text(json.dumps({"grid": d}))
print("wrote video/vd.json,", sum(h[2] for h in d["hits"]), "mismatches")
