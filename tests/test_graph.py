from pathlib import Path

import pytest

from avagraph import cli, isa, queries, store
from avagraph.model import load_report, signature

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures" / "reports"
IBEX = ROOT / "fixtures" / "ibex"
GH = ROOT / "fixtures" / "github"


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    c = store.connect(str(tmp_path / "t.rl"))
    store.seed_reference(c)
    store.ingest(c, FIX)
    yield c
    c.close()


def test_decoder_matches_disasm_on_known_words():
    assert isa.decode(0x02208533) == "mul"
    assert isa.decode(0x00100093) == "addi"
    assert isa.decode(0x00000073) == "ecall"
    assert isa.mnemonic({"disasm": "nop"}) == "addi"
    assert isa.mnemonic({"instr": "0x02208533"}) == "mul"
    assert isa.mnemonic({}) == "unknown"


def test_report_parsing_keeps_type_field_and_instruction():
    rep = load_report(FIX / "run-2026-12-01" / "bug_report_reg.json", "r1")
    assert rep.status == "failed"
    [m] = rep.mismatches
    assert (m.type, m.field, m.mnemonic, m.pc) == ("REGMISMATCH", "rd_val", "mul", "0x0000100c")
    assert m.signature == signature("REGMISMATCH", "rd_val", "mul")


def test_non_report_json_is_refused(tmp_path):
    bad = tmp_path / "bug_report.json"
    bad.write_text("{}")
    with pytest.raises(ValueError):
        load_report(bad, "r")


def test_recurring_bug_is_one_cluster_across_three_runs(conn):
    rows = queries.run(conn, "clusters")
    top = rows[0]
    assert (top["type"], top["instr"], top["runs"]) == ("REGMISMATCH", "mul", 3)
    assert sorted(top["run_ids"]) == ["run-2026-12-01", "run-2026-12-02", "run-2026-12-03"]


def test_ingest_is_idempotent(conn):
    before = list(conn.execute("MATCH (n) RETURN count(n) AS n"))[0]["n"]
    store.ingest(conn, FIX)
    after = list(conn.execute("MATCH (n) RETURN count(n) AS n"))[0]["n"]
    assert before == after


def test_fixed_and_regression_views(conn):
    fixed = {r["type"] for r in queries.run(conn, "fixed")}
    assert fixed == {"MEMMISMATCH", "TRAPMISMATCH"}   # not seen in the latest run
    assert queries.run(conn, "regressions") == []      # latest run brought nothing new


def test_untested_lists_reference_instructions_never_executed(conn):
    untested = {r["instr"] for r in queries.run(conn, "untested")}
    assert "div" in untested and "addi" not in untested


def test_link_marks_cluster_tracked(conn):
    sig = signature("REGMISMATCH", "rd_val", "mul")
    assert store.link_issue(conn, sig[:6], "HUNT-001/ai-chip-design-platform#999", "mul writeback")
    assert sig not in {r["signature"] for r in queries.run(conn, "untracked")}
    assert queries.run(conn, "clusters")[0]["issues"] == ["HUNT-001/ai-chip-design-platform#999"]


def test_cli_end_to_end_persists_store(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    db = str(tmp_path / "cli.rl")
    assert cli.main(["--store", db, "ingest", str(FIX)]) == 0
    assert cli.main(["--store", db, "--json", "ask", "clusters"]) == 0
    out = capsys.readouterr().out
    assert "REGMISMATCH" in out
    assert Path(db).exists()


@pytest.fixture()
def both(conn):
    store.ingest(conn, IBEX)
    return conn


def test_real_ibex_runs_add_coverage_and_no_mismatches(both):
    rows = list(both.execute(
        """MATCH (r:Run {source: 'ibex-vs-spike'})
           OPTIONAL MATCH (r)-[:HAS_REPORT]->(:Report)-[:FOUND]->(x:Mismatch)
           OPTIONAL MATCH (r)-[e:EXECUTED]->(:Instruction)
           RETURN count(DISTINCT r) AS runs, count(DISTINCT x) AS mm, count(DISTINCT e) AS cov"""))[0]
    assert (rows["runs"], rows["mm"]) == (4, 0) and rows["cov"] > 0
    assert "div" not in {r["instr"] for r in queries.run(both, "untested")}   # muldiv executed it


def test_blindspots_and_ibex_ingest_idempotent(both):
    spots = {(r["field"], r["missing_on"]): r for r in queries.run(both, "blindspots")}
    assert spots[("csrs", "rtl")]["runs"] == 4 and spots[("csrs", "rtl")]["sources"] == ["ibex-vs-spike"]
    before = list(both.execute("MATCH (n) RETURN count(n) AS n"))[0]["n"]
    store.ingest(both, IBEX)
    assert list(both.execute("MATCH (n) RETURN count(n) AS n"))[0]["n"] == before
    assert queries.run(both, "regressions") == []   # real runs do not move the synthetic timeline


def test_github_snapshot_loads_idempotently_with_closes(conn):
    import json
    items = json.loads((GH / "items.json").read_text(encoding="utf-8"))["items"]
    s1 = store.ingest_github(conn, GH)
    n = list(conn.execute("MATCH (n) RETURN count(n) AS n"))[0]["n"]
    store.ingest_github(conn, GH)
    assert list(conn.execute("MATCH (n) RETURN count(n) AS n"))[0]["n"] == n
    assert s1["issues"] == sum(i["kind"] == "issue" for i in items) and s1["closes"] > 0
    top = queries.run(conn, "issues")[0]
    assert top["commits"] >= 1 and top["issue"].startswith("HUNT-001/ai-chip-design-platform#")


def test_issue_naming_a_signature_is_tracked_and_flagged_if_closed_but_seen(conn, tmp_path):
    import json, shutil
    sig = signature("REGMISMATCH", "rd_val", "mul")
    shutil.copy(GH / "commits.json", tmp_path / "commits.json")
    (tmp_path / "items.json").write_text(json.dumps({"repo": "o/r", "items": [
        {"number": 1, "kind": "issue", "title": f"mul writeback {sig}", "state": "closed",
         "url": "u", "created_at": "c", "closed_at": "2026-12-02", "hex12": [sig]},
        {"number": 2, "kind": "pr", "title": "fix mul", "state": "closed", "url": "u",
         "created_at": "c", "closed_at": "d", "merged_at": "d", "closes": [1], "hex12": []}]}))
    assert store.ingest_github(conn, tmp_path)["signature_links"] == 1
    [row] = queries.run(conn, "unverified")
    assert (row["issue"], row["signature"], row["closed_by"]) == ("o/r#1", sig, ["o/r#2"])


def test_same_step_same_type_mismatches_are_all_kept(tmp_path):
    import json
    d = tmp_path / "run1"; d.mkdir()
    mm = [{"mismatch_type": "REGMISMATCH", "differing_field": "rd", "step": 5,
           "rtl_entry": {"pc": "0x10", "insn": "0x02005033"}} for _ in range(2)]
    (d / "bug_report.json").write_text(json.dumps({"status": "fail", "mismatches": mm}))
    from avagraph import model
    rep = model.load_report(d / "bug_report.json", "run1")
    assert len({m.id for m in rep.mismatches}) == 2


def test_brief_is_markdown_and_matches_the_named_questions(conn):
    from avagraph import brief
    text = brief.build(conn)
    assert text.startswith("# Verification brief")
    for title in ("New in the latest run", "Closed, but still failing", "Recurring, with no issue"):
        assert f"## {title} (" in text
    n = len(queries.run(conn, "untracked"))
    assert f"## Recurring, with no issue ({n})" in text
