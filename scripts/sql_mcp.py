"""A one-tool MCP server over the SQLite baseline (src/avagraph/sqlbase.py): read-only SQL, nothing else.

  python scripts/sql_mcp.py --db campaign.sqlite
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from avagraph import sqlbase  # noqa: E402


def handle(msg: dict, db: str):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {}},
                  "serverInfo": {"name": "ava-sql", "version": "1"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{"name": "sql", "description": "Run one read-only SQL query. " + sqlbase.SCHEMA_TEXT,
                             "inputSchema": {"type": "object", "required": ["query"],
                                             "properties": {"query": {"type": "string"}}}}]}
    elif method == "tools/call":
        try:
            if params.get("name") != "sql":
                raise ValueError("unknown tool")
            rows = sqlbase.query_readonly(db, (params.get("arguments") or {})["query"])
            result = {"content": [{"type": "text", "text": json.dumps({"rows": rows}, indent=1, default=str)}], "isError": False}
        except Exception as e:
            result = {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    a = ap.parse_args()
    for line in sys.stdin:
        if line.strip():
            out = handle(json.loads(line), a.db)
            if out is not None:
                sys.stdout.write(json.dumps(out) + "\n")
                sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
