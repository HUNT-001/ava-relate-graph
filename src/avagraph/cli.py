"""avag: build and question a verification graph from AVA runs.

  avag ingest sim_runs/            load every run directory under a path
  avag ask clusters                see `avag questions`
  avag show <signature-prefix>     every occurrence of one bug, with repro commands
  avag github fixtures/github      load issues, PRs and the commits that name them
  avag rtl fixtures/rtl            load the Ibex module hierarchy
  avag check [--fail-on returned,unverified]   exit 1 if those questions have rows (for CI)
  avag blast <module|signature|mnemonic>   what a change there can touch, and the bugs to re-check
  avag link <signature> <ref>      tie a bug signature to an issue (e.g. HUNT-001/ai-chip-design-platform#191)
  avag cypher "MATCH (n) RETURN count(n) AS n"
  avag brief                       one page of markdown: what changed, what is broken, what is untracked
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import brief, queries, rtl, store


def _print(rows, as_json: bool) -> None:
    if as_json:
        print(json.dumps(rows, indent=2, default=str))
        return
    if not rows:
        print("(no rows)")
        return
    cols = list(rows[0].keys())
    cells = [[_fmt(r.get(c)) for c in cols] for r in rows]
    width = [max(len(c), *(len(row[i]) for row in cells)) for i, c in enumerate(cols)]
    print("  ".join(c.ljust(w) for c, w in zip(cols, width)))
    print("  ".join("-" * w for w in width))
    for row in cells:
        print("  ".join(v.ljust(w) for v, w in zip(row, width)))


def _fmt(v) -> str:
    if isinstance(v, list):
        return ",".join(str(x) for x in v) or "-"
    return "-" if v is None else str(v)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="avag", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", default=store.DEFAULT_STORE,
                    help="Relate store: a .rl file, a directory, or :memory: (default %(default)s)")
    ap.add_argument("--json", action="store_true", help="print rows as JSON")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ingest", help="load AVA run directories")
    p.add_argument("path", type=Path)
    p.add_argument("--isa", default="rv32im", choices=sorted(store.isa.REFERENCE))

    p = sub.add_parser("github", help="load an issue/PR snapshot (scripts/export_github.py)")
    p.add_argument("path", type=Path)

    p = sub.add_parser("rtl", help="load the module hierarchy (scripts/export_rtl.py)")
    p.add_argument("path", type=Path)

    p = sub.add_parser("check", help="exit 1 if any of the named questions has rows (for a nightly job)")
    p.add_argument("--fail-on", default="returned,unverified",
                   help="comma-separated named questions (default %(default)s)")

    p = sub.add_parser("blast", help="blast radius of a change: modules above it, bugs to re-check")
    p.add_argument("target", help="a module name, a signature prefix or an instruction mnemonic")
    p.add_argument("--up", type=int, default=rtl.DEFAULT_UP, help="levels above the module to include (default %(default)s)")
    p.add_argument("--repro", action="store_true", help="include the command that reproduces each bug")

    p = sub.add_parser("ask", help="run a named question")
    p.add_argument("name", choices=sorted(queries.QUERIES))

    p = sub.add_parser("show", help="every occurrence of one signature")
    p.add_argument("signature")

    p = sub.add_parser("link", help="tie a signature to an issue")
    p.add_argument("signature")
    p.add_argument("ref")
    p.add_argument("--title", default="")
    p.add_argument("--url", default="")

    p = sub.add_parser("cypher", help="run raw Cypher")
    p.add_argument("query")

    p = sub.add_parser("brief", help="a one-page markdown summary")
    p.add_argument("--out", type=Path, help="write to a file instead of printing")

    sub.add_parser("questions", help="list the named questions")

    a = ap.parse_args(argv)
    if a.cmd == "questions":
        for k, (q, _) in queries.QUERIES.items():
            print(f"{k:12} {q}")
        return 0

    if a.cmd == "check":
        names = [n.strip() for n in a.fail_on.split(",") if n.strip()]
        unknown = [n for n in names if n not in queries.QUERIES]
        if unknown or not names:
            print(f"avag: unknown question {', '.join(unknown) or '(none given)'}; see `avag questions`", file=sys.stderr)
            return 2
    conn = store.connect(a.store)
    try:
        if a.cmd == "ingest":
            if not a.path.exists():
                print(f"avag: {a.path} does not exist", file=sys.stderr)
                return 2
            n = store.seed_reference(conn, a.isa)
            stats = store.ingest(conn, a.path)
            stats["reference_instructions"] = n
            print(json.dumps(stats) if a.json else
                  "ingested {runs} runs, {reports} reports, {mismatches} mismatches, "
                  "{commitlogs} commit logs into {s}".format(s=a.store, **stats))
        elif a.cmd == "github":
            if not (a.path / "items.json").exists():
                print(f"avag: {a.path} has no items.json", file=sys.stderr)
                return 2
            stats = store.ingest_github(conn, a.path)
            print(json.dumps(stats) if a.json else
                  "loaded {issues} issues, {prs} PRs, {commits} commits, {closes} closes, "
                  "{signature_links} signature links".format(**stats))
        elif a.cmd == "rtl":
            if not (a.path / "ibex_hierarchy.json").exists():
                print(f"avag: {a.path} has no ibex_hierarchy.json", file=sys.stderr)
                return 2
            stats = rtl.ingest_rtl(conn, a.path)
            print(json.dumps(stats) if a.json else
                  "loaded {modules} modules, {instantiations} instantiations, "
                  "{instruction_links} instruction links".format(**stats))
        elif a.cmd == "check":
            found = 0
            for n in names:
                rows = queries.run(conn, n)
                found += len(rows)
                print(f"{n}: {len(rows)}" + ("" if rows else "  ok"))
                for r in rows:
                    print("  " + "  ".join(f"{k}={_fmt(v)}" for k, v in r.items() if k in ("signature", "instr", "issue", "title")))
            return 1 if found else 0
        elif a.cmd == "blast":
            try:
                r = rtl.blast(conn, a.target, a.up, a.repro)
            except ValueError as e:
                print(f"avag: {e}", file=sys.stderr)
                return 1
            if a.json:
                print(json.dumps(r, indent=2, default=str))
            else:
                what = (f"bug {r['signature'][:6]} ({r['instr']}), in " if r["signature"] else
                        f"{r['instr']}, in " if r["instr"] else "")
                print(f"# a change to {what}{r['module']} reaches, going up: " +
                      (" > ".join(f"{m['module']} ({m['hops']})" for m in r["modules_above"]) or "nothing"),
                      file=sys.stderr)
                print(f"# bugs to re-check (up {r['up']} level{'s' * (r['up'] != 1)}): "
                      f"{len(r['recheck'])}", file=sys.stderr)
                _print(r["recheck"], False)
        elif a.cmd == "ask":
            print(f"# {queries.QUERIES[a.name][0]}", file=sys.stderr)
            _print(queries.run(conn, a.name), a.json)
        elif a.cmd == "show":
            _print(queries.run(conn, "detail", {"sig": a.signature}), a.json)
        elif a.cmd == "link":
            if not store.link_issue(conn, a.signature, a.ref, a.title, a.url):
                print(f"avag: no signature starts with {a.signature}", file=sys.stderr)
                return 1
            print(f"linked {a.signature} -> {a.ref}")
        elif a.cmd == "brief":
            text = brief.build(conn)
            if a.out:
                a.out.write_text(text, encoding="utf-8")
                print(f"wrote {a.out}")
            else:
                print(text, end="")
        elif a.cmd == "cypher":
            _print(list(conn.execute(a.query)), a.json)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
