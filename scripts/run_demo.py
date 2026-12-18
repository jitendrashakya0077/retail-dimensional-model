"""End-to-end demo: three loads, a Type 2 dimension, and the evidence.

    python scripts/run_demo.py

Runs the pipeline exactly the way it would run in production - one load batch at
a time, `dbt build` after each - then prints the parts worth looking at: the
history of a customer who changed, the late orders that resolved to an old
version, and a rebuild that is checked against the incremental snapshot.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DBT = shutil.which("dbt") or str(Path.home() / ".local" / "bin" / "dbt")
BATCHES = {1: "2026-11-02T02:00:00", 2: "2026-12-06T02:00:00", 3: "2026-12-16T02:00:00"}


ANSI = re.compile(r"\x1b\[[0-9;]*m")


def run(cmd, env, show=False):
    r = subprocess.run(cmd, cwd=ROOT, env={**env, "DBT_USE_COLORS": "false"},
                       capture_output=True, text=True)
    if show:
        print(r.stdout)
    if r.returncode != 0:
        print(r.stdout[-4000:]); print(r.stderr[-4000:])
        raise SystemExit(f"failed: {' '.join(map(str, cmd))}")
    return r.stdout


def table(headers, rows, width=22):
    cells = [[str(c)[:width] for c in headers]] + [[str(c)[:width] for c in r] for r in rows]
    widths = [max(len(row[i]) for row in cells) for i in range(len(headers))]
    line = "  ".join(h.ljust(w) for h, w in zip(headers, widths))
    print(line)
    print("-" * len(line))
    for row in cells[1:]:
        print("  ".join(c.ljust(w) for c, w in zip(row, widths)))


def main():
    db = ROOT / "warehouse" / "retail.duckdb"
    if db.exists():
        db.unlink()
    env = {**os.environ, "DBT_PROFILES_DIR": str(ROOT), "DUCKDB_PATH": str(db)}

    print("== generating synthetic extracts (seeded, reproducible)")
    run([sys.executable, "scripts/generate_data.py", "--out", "data/raw"], env)

    for batch, loaded_at in BATCHES.items():
        print(f"\n== load batch {batch}, landed {loaded_at}")
        run([sys.executable, "scripts/load_raw.py", "--batch", str(batch),
             "--loaded-at", loaded_at], env)
        out = ANSI.sub("", run([DBT, "build"], env))
        summary = [line.strip() for line in out.splitlines() if "Done. PASS=" in line]
        print(summary[-1] if summary else out[-800:])

    con = duckdb.connect(str(db), read_only=True)

    print("\n== customers with more than one version")
    table(["customer_id", "versions", "current"],
          con.execute("""
              select customer_id, count(*) as versions,
                     count(*) filter (where is_current) as current_versions
              from marts.dim_customers group by 1 having count(*) > 1 order by 1""").fetchall())

    print("\n== C003 history (moved Jaipur -> Pune -> Indore)")
    table(["city", "segment", "status", "valid_from", "valid_to", "is_current"],
          con.execute("""
              select city, segment, status, valid_from, valid_to, is_current
              from marts.dim_customers where customer_id = 'C003' order by valid_from""").fetchall())

    print("\n== late-arriving orders: matched to the version valid at order time")
    table(["order_id", "order_ts", "city at order time", "current city"],
          con.execute("""
              with current_version as (
                  select customer_id, city from marts.dim_customers where is_current
              )
              select f.order_id, f.order_ts, f.customer_city_at_order, c.city
              from marts.fct_orders f
              join current_version c on c.customer_id = f.customer_id
              where f.is_late_arriving order by f.order_id""").fetchall())

    print("\n== totals")
    table(["fact rows", "staged orders", "dimension rows", "raw order rows"],
          [con.execute("""
              select (select count(*) from marts.fct_orders),
                     (select count(*) from staging.stg_orders),
                     (select count(*) from marts.dim_customers),
                     (select count(*) from raw.orders)""").fetchone()])
    con.close()

    print("\n== rebuild from the landing zone, compared to the incremental snapshot")
    out = run([sys.executable, "scripts/rebuild_snapshots.py"], env)
    print("\n".join(line for line in out.splitlines() if line.strip()))

    print("\n== what a naive rebuild does instead")
    naive = ROOT / "warehouse" / "naive" / "retail.duckdb"
    naive.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(db, naive)
    c = duckdb.connect(str(naive))
    c.execute("drop table snapshots.customers_snapshot")
    c.close()
    env_naive = {**env, "DUCKDB_PATH": str(naive)}
    run([DBT, "snapshot", "--quiet"], env_naive)
    c = duckdb.connect(str(naive), read_only=True)
    rows, open_rows = c.execute("""
        select count(*), count(*) filter (where dbt_valid_to is null)
        from snapshots.customers_snapshot""").fetchone()
    c.close()
    print(f"dropping the snapshot table and re-running it once gives {rows} rows, "
          f"{open_rows} of them open: every customer's history collapsed to their current values.")


if __name__ == "__main__":
    main()
