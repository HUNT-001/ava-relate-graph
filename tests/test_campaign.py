import importlib.util
import json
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
    for q in ("regressions", "fixed", "untracked", "unverified"):
        assert got[q] == exp[q], q
    assert exp["returned"] < got["returned"]          # flaky bugs also look like returns: known limit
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
