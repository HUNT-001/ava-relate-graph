import json
import tarfile
from pathlib import Path

import pytest

from avagraph import rtl, sqlbase, store

ROOT = Path(__file__).resolve().parents[1]
CAMP = ROOT / "fixtures" / "campaign"
RTL = ROOT / "fixtures" / "rtl"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("blast")
    with tarfile.open(CAMP / "runs.tar.gz") as tf:
        tf.extractall(d, filter="data") if hasattr(tarfile, "data_filter") else tf.extractall(d)
    conn = store.connect(str(d / "c.rl"))
    store.seed_reference(conn)
    store.ingest(conn, d / "runs", base=d)
    store.ingest_github(conn, CAMP / "github")
    rtl.ingest_rtl(conn, RTL)
    db = d / "c.sqlite"
    sqlbase.build(db, d / "runs", CAMP / "github", RTL)
    yield conn, str(db)
    conn.close()


def test_hierarchy_snapshot_is_the_real_ibex_tree():
    doc = json.loads((RTL / "ibex_hierarchy.json").read_text(encoding="utf-8"))
    edges = {tuple(e) for e in doc["instantiates"]}
    assert doc["repo"] == "lowRISC/ibex" and len(doc["commit"]) == 40
    assert {("ibex_top", "ibex_core"), ("ibex_core", "ibex_ex_block"), ("ibex_ex_block", "ibex_alu"),
            ("ibex_ex_block", "ibex_multdiv_fast"), ("ibex_core", "ibex_load_store_unit"),
            ("ibex_core", "ibex_cs_registers")} <= edges
    assert all(p in {m["name"] for m in doc["modules"]} for e in edges for p in e)


def test_ingest_is_idempotent(built):
    conn, _ = built
    before = list(conn.execute("MATCH (m:Module) RETURN count(m) AS n"))[0]["n"]
    again = rtl.ingest_rtl(conn, RTL)
    assert again["modules"] == before == 30
    assert list(conn.execute("MATCH ()-[e:INSTANTIATES]->() RETURN count(e) AS n"))[0]["n"] == 34


def test_modules_above_a_leaf_go_four_levels_up(built):
    conn, _ = built
    above = {a["module"]: a["hops"] for a in rtl.blast(conn, "ibex_alu")["modules_above"]}
    assert above["ibex_ex_block"] == 1 and above["ibex_core"] == 2
    assert above["ibex_top"] == 3 and above["ibex_top_tracing"] == 4


def test_a_mulh_fix_rechecks_its_block_and_the_alu_but_not_loads_or_csrs(built):
    conn, _ = built
    r = rtl.blast(conn, "144eab")
    assert r["module"] == "ibex_multdiv_fast" and r["instr"] == "mulh"
    got = {b["instr"]: (b["hops"], b["status"]) for b in r["recheck"]}
    assert got["mulh"] == (0, "returned after its issue closed")
    assert {"mul", "divu"} <= set(got) and got["mul"][0] == 0
    assert got["addi"] == (2, "no issue") and got["sra"][0] == 2
    assert not {"sb", "sh", "lw", "csrrs"} & set(got)
    assert len(r["recheck"]) == 6
    wider = {b["instr"] for b in rtl.blast(conn, "mulh", up=2)["recheck"]}
    assert {"sb", "sh", "lw", "csrrs"} <= wider and len(wider) == 10


def test_resolve_refuses_unknown_and_ambiguous_targets(built):
    conn, _ = built
    with pytest.raises(ValueError):
        rtl.blast(conn, "nope")
    with pytest.raises(ValueError):
        rtl.blast(conn, "")
    assert rtl.blast(conn, "ibex_alu")["signature"] is None
    assert rtl.blast(conn, "sb")["module"] == "ibex_load_store_unit"


def test_sqlite_recursive_cte_gives_the_same_answer(built):
    conn, db = built
    for module, up in (("ibex_multdiv_fast", 1), ("ibex_alu", 1), ("ibex_ex_block", 1), ("ibex_multdiv_fast", 2),
                       ("ibex_load_store_unit", 3)):
        g = [(b["signature"], b["hops"]) for b in rtl.blast(conn, module, up)["recheck"]]
        s = [(b["signature"], b["hops"]) for b in sqlbase.blast_sql(db, module, up)]
        assert sorted(g) == sorted(s), (module, up)


def test_eval_answers_computed_in_plain_python_match_the_graph(built):
    import importlib.util
    conn, _ = built
    spec = importlib.util.spec_from_file_location("agent_eval", ROOT / "scripts" / "agent_eval.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    exp = {q: e for q, _, e in ev.questions_blast(json.loads((CAMP / "truth.json").read_text(encoding="utf-8")))}
    assert exp["blast_block"] == {b["signature"] for b in rtl.blast(conn, "ibex_ex_block", up=0)["recheck"]}
    assert exp["who_contains"] == {a["module"] for a in rtl.blast(conn, "ibex_alu")["modules_above"]}
    near = rtl.blast(conn, "ibex_multdiv_fast", up=1)["recheck"]
    assert exp["neighbours"] == {b["signature"] for b in near if b["module"] != "ibex_multdiv_fast"}
    assert exp["untracked_below"] == {b["signature"] for b in rtl.blast(conn, "ibex_core", up=0)["recheck"]
                                      if b["status"] == "no issue"}
    assert exp["tree_distance"] == {3}
