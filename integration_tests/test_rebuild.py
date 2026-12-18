"""Rebuilding the snapshot: the replay works, the naive rebuild does not."""

import shutil
import sys


def test_replay_rebuild_matches_the_incremental_snapshot(built):
    target = built.root / "warehouse" / "rebuild" / "retail.duckdb"
    result = built.run(
        [sys.executable, "scripts/rebuild_snapshots.py", "--to", str(target)],
        check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "identical" in result.stdout


def test_dropping_the_snapshot_and_rerunning_collapses_history(built, tmp_path):
    """Documents the limitation that motivates the replay script.

    A single pass over the current-state staging view can only produce one
    version per customer, so the rebuilt dimension is flat and every window is
    open. If dbt ever changes this behaviour, this test fails and the README
    needs updating - which is the point.
    """
    naive_dir = tmp_path / "naive"
    naive_dir.mkdir()
    naive = naive_dir / "retail.duckdb"
    shutil.copy(built.db, naive)

    import duckdb
    con = duckdb.connect(str(naive))
    con.execute("drop table snapshots.customers_snapshot")
    con.close()

    built.dbt("snapshot", "--quiet", env_extra={"DUCKDB_PATH": str(naive)})

    con = duckdb.connect(str(naive), read_only=True)
    rows, open_rows = con.execute("""
        select count(*), count(*) filter (where dbt_valid_to is null)
        from snapshots.customers_snapshot""").fetchone()
    con.close()
    assert (rows, open_rows) == (30, 30)
