import importlib.util
import json
import shutil
import tarfile
from pathlib import Path

from avagraph import store

ROOT = Path(__file__).resolve().parents[1]
CAMP = ROOT / "fixtures" / "campaign"


def _scorer():
    spec = importlib.util.spec_from_file_location("score_graph", ROOT / "scripts" / "score_graph.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_campaign_rebuilds_from_tarball_and_matches_truth(tmp_path):
    with tarfile.open(CAMP / "runs.tar.gz") as tf:
        tf.extractall(tmp_path)
    t = json.loads((CAMP / "truth.json").read_text(encoding="utf-8"))
    conn = store.connect(str(tmp_path / "c.rl"))
    try:
        s = store.ingest(conn, tmp_path / "runs", base=tmp_path)
        store.ingest_github(conn, CAMP / "github")
        assert s["runs"] == len(t["runs"]) == 384
        sc = _scorer()
        exp, got = sc.expected(t), sc.got(conn)
    finally:
        conn.close()
    for q in ("regressions", "fixed", "untracked", "unverified", "returned"):
        assert got[q] == exp[q], q
    c = sc.clustering(t)
    assert c["merged"] == ["F01", "F10"] and c["pair_recall"] == 1.0


def test_scan_baseline_agrees_with_graph(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("bench_scale", ROOT / "scripts" / "bench_scale.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    from avagraph import queries
    monkeypatch.chdir(ROOT)
    fx = ROOT / "fixtures" / "reports"
    conn = store.connect(str(tmp_path / "s.rl"))
    store.seed_reference(conn)
    store.ingest(conn, fx)
    try:
        for q in b.QUESTIONS:
            assert b.graph_answer(queries.run(conn, q), q) == b.scan(fx, q)[0], q
    finally:
        conn.close()


def test_agent_eval_answers_match_scorer_and_parse():
    spec = importlib.util.spec_from_file_location("agent_eval", ROOT / "scripts" / "agent_eval.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    t = json.loads((CAMP / "truth.json").read_text(encoding="utf-8"))
    qs = {q: exp for q, _, exp in ev.questions(t)}
    exp = _scorer().expected(t)
    for q in ("regressions", "fixed", "untracked"):
        assert qs[q] == exp[q], q
    assert {f"{t['repo']}#{n}" for n in qs["unverified"]} == exp["unverified"]
    assert ev.norm("blah\nANSWER: #4, 6") == {4, 6}
    assert ev.norm("ANSWER: none") == set()
    assert ev.norm("no line") == {"<no answer line>"}


def test_agent_eval_reads_tool_calls_and_mcp_status_from_stream():
    spec = importlib.util.spec_from_file_location("agent_eval", ROOT / "scripts" / "agent_eval.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    lines = [{"type": "system", "subtype": "init", "mcp_servers": [{"name": "ava-graph", "status": "failed"}]},
             {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__ava-graph__ask"},
                                                           {"type": "text", "text": "x"}]}},
             {"type": "result", "result": "ANSWER: 1", "num_turns": 2}]
    st = ev.parse_stream("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
    assert st["mcp"] == {"ava-graph": "failed"}
    assert st["tools"] == {"mcp__ava-graph__ask": 1} and st["result"]["num_turns"] == 2


def test_committed_stores_open_and_are_portable(tmp_path):
    from avagraph import queries
    for name, runs in (("ava.rl", 7), ("campaign.rl", 384)):
        copy = tmp_path / name                      # opening a store rewrites bytes, so use a copy
        copy.write_bytes((ROOT / "store" / name).read_bytes())
        conn = store.connect(str(copy))
        try:
            assert list(conn.execute("MATCH (r:Run) RETURN count(r) AS n"))[0]["n"] == runs
            abs_paths = list(conn.execute("MATCH (p:Report) WHERE p.path STARTS WITH '/' OR p.path CONTAINS ':' RETURN count(p) AS n"))[0]["n"]
            assert abs_paths == 0, "store holds absolute paths"
            top = queries.run(conn, "clusters")[0]
            assert top["instr"] == "mul" and top["runs"] == (3 if name == "ava.rl" else 92)
        finally:
            conn.close()


def test_hard_questions_are_answerable_from_the_graph_and_dates_are_real(tmp_path):
    import datetime
    spec = importlib.util.spec_from_file_location("agent_eval", ROOT / "scripts" / "agent_eval.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    t = json.loads((CAMP / "truth.json").read_text(encoding="utf-8"))
    hard = {q: exp for q, _, exp in ev.questions_hard(t)}
    assert len(hard) == 6 and all(hard.values())
    from avagraph import store
    db = tmp_path / "c.rl"
    shutil.copy(ROOT / "store" / "campaign.rl", db)
    c = store.connect(str(db))
    rows = lambda q: list(c.execute(q))
    dates = {r["d"] for r in rows("MATCH (r:Run) RETURN DISTINCT r.sort_key AS d")}
    for d in dates:
        datetime.date.fromisoformat(d[:10])          # every night has a real calendar date
    prs = {r["n"] for r in rows(
        """MATCH (r:Run {night: 12})-[:HAS_REPORT]->(:Report)-[:FOUND]->(:Mismatch)-[:INSTANCE_OF]->(:Signature)
                 -[:TRACKED_BY]->(:Issue {state: 'closed'})<-[:CLOSES]-(p:PR) WHERE p.merged_at IS NOT NULL
           RETURN DISTINCT p.number AS n""")}
    assert prs == hard["pr_unverified"]
    n = rows("""MATCH (r:Run)-[:HAS_REPORT]->(:Report)-[:FOUND]->(:Mismatch)-[:INSTANCE_OF]->(s:Signature)
                WHERE NOT (s)-[:TRACKED_BY]->(:Issue) RETURN count(DISTINCT r) AS n""")[0]["n"]
    assert {n} == hard["untracked_runs"]
    late = rows("""MATCH (i:Issue {state: 'closed'})<-[:TRACKED_BY]-(:Signature)<-[:INSTANCE_OF]-(:Mismatch)
                         <-[:FOUND]-(:Report)<-[:HAS_REPORT]-(r:Run)
                   WHERE r.sort_key > i.closed_at RETURN count(DISTINCT r) AS n""")[0]["n"]
    assert {late} == hard["late_runs"]


def test_real_history_questions_match_the_graph(tmp_path):
    spec = importlib.util.spec_from_file_location("agent_eval", ROOT / "scripts" / "agent_eval.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    exp = {q: e for q, _, e in ev.questions_real()}
    assert len(exp) == 6 and all(exp.values())
    c = store.connect(str(tmp_path / "r.rl"))
    store.ingest_github(c, ev.GH_REAL)
    rows = lambda q: list(c.execute(q))
    assert {r["n"] for r in rows("""MATCH (i:Issue {state: 'closed'})<-[:REFERENCES]-(c:Commit)
                                    WITH i, count(DISTINCT c) AS k WHERE k >= 5 RETURN i.number AS n""")} == exp["r_busy_closed"]
    assert {r["n"] for r in rows("""MATCH (i:Issue {state: 'open'})<-[:REFERENCES]-(:Commit)-[:MERGES]->(:PR)
                                    RETURN DISTINCT i.number AS n""")} == exp["r_open_merged"]
    assert {r["n"] for r in rows("""MATCH (i:Issue)<-[:CLOSES]-(p:PR) WITH i, count(DISTINCT p) AS k
                                    WHERE k > 1 RETURN i.number AS n""")} == exp["r_two_closers"]
    assert {rows("""MATCH (i:Issue {state: 'closed'}) WHERE NOT (:PR)-[:CLOSES]->(i)
                    RETURN count(i) AS n""")[0]["n"]} == exp["r_closed_orphans"]


def test_fingerprint_splits_the_merged_faults_and_is_scored_from_the_graph(tmp_path):
    from avagraph import queries
    sc = _scorer()
    t = json.loads((CAMP / "truth.json").read_text(encoding="utf-8"))
    db = tmp_path / "c.rl"
    shutil.copy(ROOT / "store" / "campaign.rl", db)
    c = store.connect(str(db))
    try:
        gc = sc.graph_clustering(c, t)
        v = queries.run(c, "variants")
    finally:
        c.close()
    assert gc["mismatches"] == 312
    assert gc["by_signature"] == {"pair_precision": 0.868, "pair_recall": 1.0}
    assert gc["by_signature_and_fingerprint"] == {"pair_precision": 1.0, "pair_recall": 1.0}
    assert len(v) == 1 and v[0]["instr"] == "mul" and sorted(v[0]["masks"]) == ["0x1", "0xffff0000"]


def test_bug_picture_reads_its_labels_from_the_store(tmp_path):
    spec = importlib.util.spec_from_file_location("draw_bug", ROOT / "scripts" / "draw_bug.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    db = tmp_path / "c.rl"
    shutil.copy(ROOT / "store" / "campaign.rl", db)
    c = store.connect(str(db))
    try:
        d = mod.collect(c, "144eab")
    finally:
        c.close()
    assert d["sig"]["instr"] == "mulh" and d["masks"] == ["0x80000000"]
    assert d["issue"]["ref"].endswith("#6") and d["issue"]["prs"] == ["ava-campaign/core#106"]
    assert d["closed_night"] == 5 and sorted(n for n, k in d["hits"].items() if k) == [2, 3, 4, 10, 11, 12]


def test_sqlite_baseline_holds_the_same_facts_and_answers_the_hard_questions(tmp_path):
    from avagraph import sqlbase
    spec = importlib.util.spec_from_file_location("agent_eval", ROOT / "scripts" / "agent_eval.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    t = json.loads((CAMP / "truth.json").read_text(encoding="utf-8"))
    hard = {q: e for q, _, e in ev.questions_hard(t)}
    with tarfile.open(CAMP / "runs.tar.gz") as tf:
        tf.extractall(tmp_path, filter="data") if hasattr(tarfile, "data_filter") else tf.extractall(tmp_path)
    db = tmp_path / "c.sqlite"
    assert sqlbase.build(db, tmp_path / "runs", CAMP / "github") == {"runs": 384, "mismatches": 312}
    q = lambda sql: sqlbase.query_readonly(str(db), sql)
    assert {r["n"] for r in q("""SELECT DISTINCT p.number AS n FROM prs p JOIN pr_closes c ON c.pr_number = p.number
        JOIN issues i ON i.number = c.issue_number JOIN signature_issue si ON si.issue_number = i.number
        JOIN mismatches m ON m.signature = si.signature JOIN runs r ON r.id = m.run_id
        WHERE p.merged_at IS NOT NULL AND i.state = 'closed' AND r.night = 12""")} == hard["pr_unverified"]
    assert {q("""SELECT count(DISTINCT m.run_id) AS n FROM mismatches m
        WHERE m.signature NOT IN (SELECT signature FROM signature_issue)""")[0]["n"]} == hard["untracked_runs"]
    assert {q("""SELECT count(DISTINCT m.run_id) AS n FROM issues i JOIN signature_issue si ON si.issue_number = i.number
        JOIN mismatches m ON m.signature = si.signature JOIN runs r ON r.id = m.run_id
        WHERE i.state = 'closed' AND r.started_at > i.closed_at""")[0]["n"]} == hard["late_runs"]
    with __import__("pytest").raises(Exception):
        q("DELETE FROM runs")
