"""Land one source extract batch into the raw layer.

The raw layer is append-only on purpose: every load is kept, with the time it
landed. Deduplication happens in staging, never here, so a mistake in the
dedupe logic can always be re-run against the original loads.

    python scripts/load_raw.py --batch 1
    python scripts/load_raw.py --batch 1 --duckdb warehouse/retail.duckdb
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import duckdb

DDL = {
    "customers": """
        create table if not exists raw.customers (
            customer_id varchar,
            email       varchar,
            full_name   varchar,
            city        varchar,
            segment     varchar,
            status      varchar,
            updated_at  timestamp,
            _loaded_at  timestamp
        )
    """,
    "orders": """
        create table if not exists raw.orders (
            order_id    varchar,
            customer_id varchar,
            order_ts    timestamp,
            quantity    integer,
            unit_price  decimal(10,2),
            status      varchar,
            ingested_at timestamp,
            _loaded_at  timestamp
        )
    """,
}

COLUMNS = {
    "customers": ["customer_id", "email", "full_name", "city", "segment", "status", "updated_at"],
    "orders": ["order_id", "customer_id", "order_ts", "quantity", "unit_price", "status", "ingested_at"],
}


def load(duckdb_path: str, batch: int, raw_dir: Path, loaded_at: str | None = None) -> dict[str, int]:
    con = duckdb.connect(duckdb_path)
    con.execute("create schema if not exists raw")
    counts: dict[str, int] = {}
    try:
        for table in ("customers", "orders"):
            path = raw_dir / f"{table}_batch_{batch}.csv"
            if not path.exists():
                raise FileNotFoundError(f"missing extract: {path}")
            con.execute(DDL[table])
            cols = COLUMNS[table]
            select = ", ".join(f"{c}::{_cast(table, c)}" for c in cols)
            con.execute(
                f"insert into raw.{table} select {select}, "
                f"coalesce(cast(? as timestamp), now()) from read_csv_auto(?, header=true)",
                [loaded_at, str(path)],
            )
            counts[table] = con.execute(f"select count(*) from raw.{table}").fetchone()[0]
    finally:
        con.close()
    return counts


def _cast(table: str, column: str) -> str:
    numeric = {"quantity": "integer", "unit_price": "decimal(10,2)"}
    times = {"updated_at", "order_ts", "ingested_at"}
    if column in numeric:
        return numeric[column]
    if column in times:
        return "timestamp"
    return "varchar"


def reset(duckdb_path: str) -> None:
    con = duckdb.connect(duckdb_path)
    con.execute("drop schema if exists raw cascade")
    con.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, required=True, choices=[1, 2, 3])
    ap.add_argument("--duckdb", default=os.environ.get("DUCKDB_PATH", "warehouse/retail.duckdb"))
    ap.add_argument("--raw-dir", default="data/raw")
    ap.add_argument("--loaded-at", default=None,
                    help="override the landing timestamp (ISO 8601); defaults to now()")
    ap.add_argument("--reset", action="store_true", help="drop the raw schema first")
    args = ap.parse_args()
    Path(args.duckdb).parent.mkdir(parents=True, exist_ok=True)
    if args.reset:
        reset(args.duckdb)
    counts = load(args.duckdb, args.batch, Path(args.raw_dir), args.loaded_at)
    print(f"batch {args.batch} landed: " + ", ".join(f"{k}={v} rows total" for k, v in counts.items()))


if __name__ == "__main__":
    main()
