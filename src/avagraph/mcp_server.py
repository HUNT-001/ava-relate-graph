"""MCP server (stdio) that lets a coding agent ask the verification graph questions.

  avag-mcp --store store/ava.rl

Speaks JSON-RPC 2.0, one message per line, as the MCP stdio transport defines.
No SDK needed: the server only implements initialize, ping, tools/list and
tools/call. Each call opens the store, answers, and closes it again.
"""
from __future__ import annotations

import argparse
import json
import relate
import re
import sys
from pathlib import Path

from . import __version__, queries, rtl, store

PROTOCOL = "2025-06-18"
SCHEMA = (
    "Nodes: Run{id,night,sort_key,source} Report{path,status,total_steps} "
    "Mismatch{id,type,field,step,rtl_value,iss_value,run_id} Signature{id,type,field,mnemonic} "
    "Fingerprint{id,mask} Instruction{mnemonic,isa} PC{addr} Log{sha256} Field{name} "
    "Module{name,file} Issue{ref,number,title,state,closed_at} PR{ref,number,title,state,merged_at} Commit{sha,date,subject}. "
    "Edges: (Run)-[:HAS_REPORT]->(Report)-[:FOUND]->(Mismatch)-[:INSTANCE_OF]->(Signature)-[:ON]->(Instruction); "
    "(Mismatch)-[:HAS_FINGERPRINT]->(Fingerprint)-[:REFINES]->(Signature); (Mismatch)-[:AT]->(PC); (Run)-[:EXECUTED{count}]->(Instruction); (Signature)-[:TRACKED_BY]->(Issue); "
    "(PR)-[:CLOSES]->(Issue); (Commit)-[:REFERENCES]->(Issue|PR); (Commit)-[:MERGES]->(PR); "
    "(Run)-[:AT_COMMIT]->(Commit); (Report)-[:NOT_COMPARED{side}]->(Field); "
    "(Module)-[:INSTANTIATES]->(Module) (parent to child, up to 4 levels deep); (Instruction)-[:IMPLEMENTED_IN]->(Module). "
    "A Signature id is the 12-hex bug id; Run.night is 1-12 for campaign runs."
)


def tools() -> list:
    names = sorted(queries.QUERIES)
    return [
        {"name": "ask",
         "description": "Prefer this first: ask the AVA verification graph a named question. " +
                        " ".join(f"{k}: {queries.QUERIES[k][0]}" for k in names),
         "inputSchema": {"type": "object", "required": ["question"],
                         "properties": {"question": {"type": "string", "enum": names}}}},
        {"name": "show_signature",
         "description": "Every occurrence of one bug signature (prefix is enough): run, step, PC, "
                        "RTL vs ISS values and the command that reproduces it.",
         "inputSchema": {"type": "object", "required": ["signature"],
                         "properties": {"signature": {"type": "string"}}}},
        {"name": "cypher",
         "description": "Run a read-only Cypher query when no named question fits (counts, per-night or "
                        "per-run breakdowns, joins). Schema: " + SCHEMA,
         "inputSchema": {"type": "object", "required": ["query"],
                         "properties": {"query": {"type": "string"}}}},
        {"name": "blast_radius",
         "description": "Which bugs to re-check after a change. Give a module (ibex_multdiv_fast), a bug signature "
                        "prefix or an instruction mnemonic. Returns the modules above it and the bugs located under "
                        "its parent blocks, nearest first, with their issue status. `up` = levels above to include "
                        "(default 1). Structural, from the instantiation tree; not signal-level data flow.",
         "inputSchema": {"type": "object", "required": ["target"],
                         "properties": {"target": {"type": "string"}, "up": {"type": "integer", "minimum": 0,
                                                                              "maximum": 8}}}},
        {"name": "link_issue",
         "description": "Record that a bug signature is tracked by an issue (owner/repo#N).",
         "inputSchema": {"type": "object", "required": ["signature", "ref"],
                         "properties": {"signature": {"type": "string"}, "ref": {"type": "string"},
                                        "title": {"type": "string"}}}},
    ]


def call(store_path: str, name: str, args: dict):
    if name == "cypher":
        # the engine itself refuses writes on a read-only connection
        ro = relate.connect(store_path, read_only=True)
        try:
            return {"rows": list(ro.execute(args["query"]))}
        except relate.OperationalError as e:
            raise ValueError(f"cypher is read-only here; use link_issue to write ({e})")
        finally:
            ro.close()
    conn = store.connect(store_path)
    try:
        if name == "ask":
            q = args.get("question")
            if q not in queries.QUERIES:
                raise ValueError(f"unknown question {q!r}; one of {sorted(queries.QUERIES)}")
            return {"question": queries.QUERIES[q][0], "rows": queries.run(conn, q)}
        if name == "show_signature":
            return {"rows": queries.run(conn, "detail", {"sig": args["signature"]})}
        if name == "blast_radius":
            return rtl.blast(conn, args["target"], int(args.get("up", rtl.DEFAULT_UP)))
        if name == "link_issue":
            ok = store.link_issue(conn, args["signature"], args["ref"], args.get("title", ""))
            if not ok:
                raise ValueError(f"no signature starts with {args['signature']!r}")
            return {"linked": True, "signature": args["signature"], "ref": args["ref"]}
        raise ValueError(f"unknown tool {name!r}")
    finally:
        conn.close()


def handle(msg: dict, store_path: str):
    """One JSON-RPC message in, one response out (None for notifications)."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "ava-relate-graph", "version": __version__}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tools()}
    elif method == "tools/call":
        try:
            data = call(store_path, params.get("name"), params.get("arguments") or {})
            result = {"content": [{"type": "text", "text": json.dumps(data, indent=1, default=str)}],
                      "isError": False}
        except Exception as e:  # reported to the agent as a tool error, not a protocol error
            result = {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="avag-mcp", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", default=store.DEFAULT_STORE)
    a = ap.parse_args(argv)
    path = a.store if a.store == ":memory:" else str(Path(a.store).resolve())
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            out = handle(msg, path)
        if out is not None:
            sys.stdout.write(json.dumps(out, default=str) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
