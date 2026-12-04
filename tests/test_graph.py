from pathlib import Path

import pytest

from avagraph import cli, isa, queries, store
from avagraph.model import load_report, signature

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures" / "reports"
IBEX = ROOT / "fixtures" / "ibex"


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
