import json
import subprocess
import sys
from pathlib import Path

from avagraph import mcp_server, store

ROOT = Path(__file__).resolve().parents[1]


def _store(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    db = str(tmp_path / "m.rl")
    c = store.connect(db)
    store.seed_reference(c)
    store.ingest(c, ROOT / "fixtures" / "reports")
    c.close()
    return db


def _call(db, name, args):
    return mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": name, "arguments": args}}, db)["result"]


def test_tools_answer_questions_and_refuse_writes(tmp_path, monkeypatch):
    db = _store(tmp_path, monkeypatch)
    names = {t["name"] for t in mcp_server.tools()}
    assert names == {"ask", "show_signature", "cypher", "link_issue"}
    r = _call(db, "ask", {"question": "clusters"})
    assert not r["isError"] and json.loads(r["content"][0]["text"])["rows"][0]["instr"] == "mul"
    assert _call(db, "cypher", {"query": "MATCH (n) DETACH DELETE n"})["isError"]
    assert _call(db, "ask", {"question": "nope"})["isError"]
    assert mcp_server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}, db) is None


def test_stdio_session_end_to_end(tmp_path, monkeypatch):
    db = _store(tmp_path, monkeypatch)
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "show_signature", "arguments": {"signature": "d31618"}}}]
    p = subprocess.run([sys.executable, "-m", "avagraph.mcp_server", "--store", db],
                       input="".join(json.dumps(m) + "\n" for m in msgs),
                       capture_output=True, text=True, cwd=ROOT,
                       env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")}, timeout=60)
    out = [json.loads(x) for x in p.stdout.splitlines()]
    assert [o["id"] for o in out] == [1, 2, 3]
    assert out[0]["result"]["serverInfo"]["name"] == "ava-relate-graph"
    assert len(json.loads(out[2]["result"]["content"][0]["text"])["rows"]) == 3
