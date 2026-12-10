import tarfile
from pathlib import Path

from avagraph import cli, store

ROOT = Path(__file__).resolve().parents[1]
CAMP = ROOT / "fixtures" / "campaign"


def test_check_fails_on_a_bug_that_came_back_and_passes_on_an_empty_store(tmp_path, capsys):
    with tarfile.open(CAMP / "runs.tar.gz") as tf:
        tf.extractall(tmp_path, filter="data") if hasattr(tarfile, "data_filter") else tf.extractall(tmp_path)
    db = str(tmp_path / "c.rl")
    c = store.connect(db)
    store.seed_reference(c)
    store.ingest(c, tmp_path / "runs", base=tmp_path)
    store.ingest_github(c, CAMP / "github")
    c.close()
    assert cli.main(["--store", db, "check"]) == 1
    out = capsys.readouterr().out
    assert "returned: " in out and "144eab4d956a" in out
    assert cli.main(["--store", db, "check", "--fail-on", "regressions"]) == 1
    empty = str(tmp_path / "e.rl")
    assert cli.main(["--store", empty, "check"]) == 0
    assert "returned: 0  ok" in capsys.readouterr().out


def test_check_rejects_unknown_questions(tmp_path, capsys):
    assert cli.main(["--store", str(tmp_path / "x.rl"), "check", "--fail-on", "nope"]) == 2
    assert "unknown question nope" in capsys.readouterr().err
