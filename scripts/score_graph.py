"""Score the graph's answers against what the fault campaign actually injected.

  python scripts/score_graph.py --store store/campaign.rl --truth fixtures/campaign/truth.json

The expected answers are computed from truth.json alone (which faults fired in
which runs, on which nights, and which issues were closed when). The graph's
answers come from the same named questions a user or an agent asks. Writes
results/graph_vs_truth.json and prints a table.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from avagraph import queries, store  # noqa: E402


def expected(t: dict) -> dict:
    last = t["nights"]
    nights = {f["id"]: set() for f in t["faults"]}
    for r in t["runs"]:
        for x in r["fired"]:
            nights[x["fault"]].add(r["night"])
    sig = {f["id"]: f["signature"] for f in t["faults"]}
    by_sig: dict = {}
    for fid, ns in nights.items():
        by_sig.setdefault(sig[fid], set()).update(ns)
    tracked = {i["signature"] for i in t["issues"]}
    returned = {sig[f["id"]] for f in t["faults"] if len(f["nights"]) > 1}   # brought back after a fix
    return {
        "regressions": {s for s, ns in by_sig.items() if ns == {last}},
        "fixed": {s for s, ns in by_sig.items() if ns and last not in ns},
        "untracked": {s for s in by_sig if s not in tracked},
        "unverified": {i["ref"] for i in t["issues"] if i["state"] == "closed" and last in nights[i["fault"]]},
        "returned": returned,
    }


def got(conn) -> dict:
    key = {"unverified": "issue"}
    return {q: {r[key.get(q, "signature")] for r in queries.run(conn, q)}
            for q in ("regressions", "fixed", "untracked", "unverified", "returned")}


def pr(exp: set, ans: set) -> dict:
    tp = len(exp & ans)
    return {"expected": len(exp), "answered": len(ans), "correct": tp,
            "precision": round(tp / len(ans), 3) if ans else (1.0 if not exp else 0.0),
            "recall": round(tp / len(exp), 3) if exp else 1.0,
            "missed": sorted(exp - ans), "extra": sorted(ans - exp)}


def clustering(t: dict) -> dict:
    """Pairwise: two mismatches should share a signature exactly when one fault caused both."""
    ms = [(m["fault"], f"{m['type']}|{m['field']}|{m['mnemonic']}") for r in t["runs"] for m in r["reported"]]
    tp = fp = fn = 0
    for (fa, sa), (fb, sb) in itertools.combinations(ms, 2):
        same_f, same_s = fa == fb, sa == sb
        tp += same_f and same_s
        fp += same_s and not same_f
        fn += same_f and not same_s
    faults = t["faults"]
    return {"mismatches": len(ms), "faults": len(faults),
            "signatures": len({f["signature"] for f in faults}),
            "pair_precision": round(tp / (tp + fp), 3), "pair_recall": round(tp / (tp + fn), 3),
            "merged": sorted({f["id"] for f in faults if sum(g["signature"] == f["signature"] for g in faults) > 1}),
            "blamed_on_wrong_instruction": sorted(f"{f['id']}: injected on {f['injected_on']}, reported on {f['reported_as'][2]}"
                                                  for f in faults if f["reported_as"][2] != f["injected_on"])}


def graph_clustering(conn, t: dict) -> dict:
    """The same pairwise score, but read back from the graph: each Mismatch node is matched to the fault that
    caused it (by run and step), and clustered by its Signature, then by Signature plus Fingerprint."""
    fault = {(r["run"], m["step"]): m["fault"] for r in t["runs"] for m in r["reported"]}
    rows = list(conn.execute(
        """MATCH (x:Mismatch)-[:INSTANCE_OF]->(s:Signature)
           OPTIONAL MATCH (x)-[:HAS_FINGERPRINT]->(f:Fingerprint)
           RETURN x.run_id AS run, x.step AS step, s.id AS sig, f.id AS fp"""))
    items = [(fault[(r["run"], r["step"])], r["sig"], f"{r['sig']}/{r['fp']}") for r in rows]

    def score(idx):
        tp = fp = fn = 0
        for a, b in itertools.combinations(items, 2):
            same_f, same_k = a[0] == b[0], a[idx] == b[idx]
            tp += same_f and same_k
            fp += same_k and not same_f
            fn += same_f and not same_k
        return {"pair_precision": round(tp / (tp + fp), 3), "pair_recall": round(tp / (tp + fn), 3)}
    return {"mismatches": len(items), "by_signature": score(1), "by_signature_and_fingerprint": score(2)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", default="store/campaign.rl")
    ap.add_argument("--truth", type=Path, default=ROOT / "fixtures" / "campaign" / "truth.json")
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "graph_vs_truth.json")
    a = ap.parse_args(argv)
    t = json.loads(a.truth.read_text(encoding="utf-8"))
    conn = store.connect(a.store)
    try:
        g = got(conn)
    finally:
        conn.close()
    exp = expected(t)
    conn = store.connect(a.store)
    try:
        gc = graph_clustering(conn, t)
    finally:
        conn.close()
    res = {"questions": {q: pr(exp[q], g[q]) for q in exp}, "clustering": clustering(t), "clustering_in_graph": gc}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(f"{'question':12} {'expected':>8} {'answered':>8} {'correct':>7} {'precision':>9} {'recall':>6}")
    for q, s in res["questions"].items():
        print(f"{q:12} {s['expected']:8} {s['answered']:8} {s['correct']:7} {s['precision']:9} {s['recall']:6}")
    c = res["clustering"]
    print(f"\nsignature clustering over {c['mismatches']} mismatches from {c['faults']} faults: "
          f"pair precision {c['pair_precision']}, recall {c['pair_recall']}; merged {c['merged']}")
    gc = res["clustering_in_graph"]
    print(f"read back from the graph ({gc['mismatches']} mismatches): signature {gc['by_signature']}; "
          f"signature + fingerprint {gc['by_signature_and_fingerprint']}")
    for x in c["blamed_on_wrong_instruction"]:
        print(f"  {x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
