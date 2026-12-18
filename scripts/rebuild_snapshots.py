"""Rebuild the Type 2 snapshot from scratch, by replaying the loads in order.

This exists because `dbt snapshot --full-refresh` does not do what people expect
it to. The snapshot reads a current-state view, so a single pass over today's
data can only ever produce one version per customer: the history lives in the
snapshot table itself, not upstream. Dropping that table and re-running the
snapshot gives you a flat dimension with every row open, and every fact that
used to point at an old version now points at the wrong one.

The safe rebuild is the same operation that built the table the first time:
replay the immutable landing zone, one load at a time, running the snapshot
after each load. That is what this script does, into a separate database, and
then it compares the result to the incremental snapshot row for row.

    python scripts/rebuild_snapshots.py
    python scripts/rebuild_snapshots.py --to warehouse/rebuild/retail.duckdb
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]


def run(cmd: list[str], env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stdout[-3000:])
        print(result.stderr[-3000:])
        raise SystemExit(f"command failed: {' '.join(cmd)}")
    return result


def replay(target: Path, batches: list[int], env: dict[str, str], root: Path) -> None:
    if target.exists():
        target.unlink()
    for batch in batches:
        run([sys.executable, "scripts/load_raw.py", "--batch", str(batch), "--duckdb", str(target)],
            env, root)
        # The snapshot selects from the staging view, so build the view first.
        run([DBT, "run", "--select", "stg_customers", "--quiet"], env, root)
        run([DBT, "snapshot", "--quiet"], env, root)


def snapshot_rows(db: Path) -> list[tuple]:
    con = duckdb.connect(str(db), read_only=True)
    try:
        cols = [r[0] for r in con.execute(
            "select column_name from information_schema.columns "
            "where table_schema='snapshots' and table_name='customers_snapshot' "
            "order by ordinal_position").fetchall()]
        rows = con.execute(
            f"select {', '.join(cols)} from snapshots.customers_snapshot "
            "order by customer_id, dbt_valid_from").fetchall()
        return [tuple(r) for r in rows]
    finally:
        con.close()


def main() -> None:
    global DBT
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="source", default="warehouse/retail.duckdb",
                    help="incremental warehouse to compare against")
    ap.add_argument("--to", dest="target", default="warehouse/rebuild/retail.duckdb",
                    help="fresh database to rebuild into (must keep the file name retail.duckdb)")
    ap.add_argument("--batches", default="1,2,3")
    args = ap.parse_args()

    DBT = shutil.which("dbt") or str(Path.home() / ".local" / "bin" / "dbt")
    if not Path(DBT).exists():
        raise SystemExit("dbt not found on PATH; pip install -r requirements.txt")

    batches = [int(b) for b in args.batches.split(",")]
    target = Path(args.target)
    target.parent.mkdir(parents=True, exist_ok=True)

    env = {**os.environ,
           "DBT_PROFILES_DIR": str(ROOT),
           "DUCKDB_PATH": str(target.resolve())}

    print(f"replaying batches {batches} into {target}")
    replay(target, batches, env, ROOT)

    incremental = snapshot_rows(Path(args.source))
    rebuilt = snapshot_rows(target)

    print(f"incremental snapshot: {len(incremental)} rows")
    print(f"rebuilt snapshot:     {len(rebuilt)} rows")

    only_incremental = [r for r in incremental if r not in set(rebuilt)]
    only_rebuilt = [r for r in rebuilt if r not in set(incremental)]

    if only_incremental or only_rebuilt:
        print(f"MISMATCH: {len(only_incremental)} rows only in the incremental build, "
              f"{len(only_rebuilt)} only in the rebuild")
        for row in (only_incremental + only_rebuilt)[:5]:
            print("  ", row)
        raise SystemExit(1)

    print(f"identical: {len(incremental)} rows match on every column")
    print("the replay rebuild is equivalent to the incremental build")


if __name__ == "__main__":
    main()
