"""Snapshot the issue/PR history of an AVA checkout into JSON that avag can ingest.

  python scripts/export_github.py --ava ../ai-chip-design-platform --out fixtures/github

commits.json: every commit whose message names #NNN, with the numbers it names.
items.json:   every issue and PR of the GitHub repo (title, state, dates, url),
              the issues a PR closes ("closes/fixes/resolves #N"), and any
              12-hex-digit tokens in the text, which may be bug signatures.

The snapshot is committed, so the graph rebuilds offline. Set GITHUB_TOKEN for
a higher rate limit; without it the public API is used (a few requests).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

REF = re.compile(r"#(\d+)\b")
CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s*#(\d+)", re.I)
HEX12 = re.compile(r"\b[0-9a-f]{12}\b")


def remote_repo(ava: Path) -> str:
    url = subprocess.run(["git", "-C", str(ava), "remote", "get-url", "origin"],
                         capture_output=True, text=True, check=True).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", url)
    if not m:
        raise SystemExit(f"export_github: origin {url!r} is not a GitHub repo; pass --repo")
    return m.group(1)


def commits(ava: Path) -> list:
    out = subprocess.run(["git", "-C", str(ava), "log", "--format=%H%x1f%cI%x1f%s%x1f%b%x1e"],
                         capture_output=True, text=True, check=True, encoding="utf-8").stdout
    rows = []
    for rec in out.split("\x1e"):
        parts = rec.strip("\n").split("\x1f")
        if len(parts) != 4:
            continue
        sha, date, subject, body = parts
        refs = sorted({int(n) for n in REF.findall(subject + "\n" + body)})
        merged = re.match(r"Merge pull request #(\d+)", subject)
        if refs:
            rows.append({"sha": sha, "date": date, "subject": subject, "refs": refs,
                         "merges_pr": int(merged.group(1)) if merged else None})
    return rows


def items(repo: str) -> list:
    token = os.environ.get("GITHUB_TOKEN")
    rows, page = [], 1
    while True:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/issues?state=all&per_page=100&page={page}",
            headers={"Accept": "application/vnd.github+json",
                     **({"Authorization": f"Bearer {token}"} if token else {})})
        with urllib.request.urlopen(req, timeout=30) as r:
            batch = json.load(r)
        if not batch:
            return sorted(rows, key=lambda x: x["number"])
        for it in batch:
            text = (it.get("title") or "") + "\n" + (it.get("body") or "")
            is_pr = "pull_request" in it
            rows.append({
                "number": it["number"], "kind": "pr" if is_pr else "issue",
                "title": it["title"], "state": it["state"], "url": it["html_url"],
                "created_at": it["created_at"], "closed_at": it.get("closed_at"),
                "merged_at": (it.get("pull_request") or {}).get("merged_at"),
                "closes": sorted({int(n) for n in CLOSES.findall(text)}) if is_pr else [],
                "hex12": sorted(set(HEX12.findall(text))),
            })
        page += 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ava", type=Path, required=True)
    ap.add_argument("--repo", help="owner/name (default: the checkout's origin)")
    ap.add_argument("--out", type=Path, default=Path("fixtures/github"))
    a = ap.parse_args(argv)
    repo = a.repo or remote_repo(a.ava)
    a.out.mkdir(parents=True, exist_ok=True)
    c, i = commits(a.ava), items(repo)
    (a.out / "commits.json").write_text(json.dumps({"repo": repo, "commits": c}, indent=1) + "\n", encoding="utf-8")
    (a.out / "items.json").write_text(json.dumps({"repo": repo, "items": i}, indent=1) + "\n", encoding="utf-8")
    print(f"{repo}: {len(c)} referencing commits, {sum(x['kind'] == 'issue' for x in i)} issues, "
          f"{sum(x['kind'] == 'pr' for x in i)} PRs -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
