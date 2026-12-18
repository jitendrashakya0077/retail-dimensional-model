"""Generate the synthetic source extracts this project models.

The data is invented. It exists to create the two situations a Type 2
dimension is actually for:

  * a customer attribute changes after the fact (someone moves city, changes
    segment, churns), so history has to be preserved;
  * an order arrives late - its business timestamp is in the past, and it
    lands after the customer has already changed - so the fact has to be
    matched to the dimension version that was valid when the order happened.

Everything is seeded, so two runs produce byte-identical CSVs.

    python scripts/generate_data.py --out data/raw
"""
from __future__ import annotations

import argparse
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

SEED = 20261218

CITIES = ["Agra", "Delhi", "Jaipur", "Lucknow", "Pune", "Mumbai", "Indore"]
SEGMENTS = ["retail", "smb", "enterprise"]
STATUSES = ["active", "suspended", "churned"]
FIRST = ["Asha", "Ravi", "Neha", "Vikram", "Priya", "Arjun", "Meera", "Karan",
         "Sneha", "Rahul", "Divya", "Amit", "Pooja", "Nitin", "Ritu", "Sanjay",
         "Kavita", "Manoj", "Anita", "Deepak", "Shweta", "Gaurav", "Lata",
         "Farhan", "Isha", "Tarun", "Bhavna", "Yash", "Nisha", "Omkar"]
LAST = ["Sharma", "Verma", "Patel", "Iyer", "Nair", "Gupta", "Reddy", "Bose",
        "Khan", "Joshi", "Mehta", "Rao", "Singh", "Das", "Chopra"]

# Batch load timestamps are fixed so the demo and the tests are reproducible.
BATCH_LOADED_AT = {
    1: "2026-11-02T02:00:00",
    2: "2026-12-06T02:00:00",
    3: "2026-12-16T02:00:00",
}

# (customer_id, column, new_value) applied at the batch that owns the change.
CHANGES = {
    2: [("C003", "city", "Pune"),
        ("C007", "segment", "enterprise"),
        ("C012", "status", "churned"),
        ("C021", "city", "Mumbai"),
        ("C021", "segment", "smb")],
    3: [("C003", "city", "Indore"),
        ("C007", "status", "suspended")],
}


def customers(rng: random.Random) -> list[dict]:
    rows = []
    for i in range(1, 31):
        cid = f"C{i:03d}"
        first = FIRST[(i - 1) % len(FIRST)]
        last = LAST[(i - 1) % len(LAST)]
        rows.append({
            "customer_id": cid,
            "email": f"{first.lower()}.{last.lower()}{i}@example.com",
            "full_name": f"{first} {last}",
            "city": rng.choice(CITIES),
            "segment": rng.choice(SEGMENTS),
            "status": "active",
            "updated_at": "2026-11-01T09:00:00",
        })
    return rows


def orders(rng: random.Random, batch: int, customers_: list[dict]) -> list[dict]:
    """One row per order. Batch 2 also carries late and corrected orders."""
    rows: list[dict] = []
    spec = {
        1: (80, datetime(2026, 11, 10, 8), datetime(2026, 11, 30, 20)),
        2: (60, datetime(2026, 12, 6, 8), datetime(2026, 12, 14, 20)),
        3: (40, datetime(2026, 12, 15, 8), datetime(2026, 12, 17, 20)),
    }[batch]
    count, start, end = spec
    span = int((end - start).total_seconds())
    ids = [c["customer_id"] for c in customers_]

    def make(order_id: str, ts: datetime, ingested: datetime) -> dict:
        return {
            "order_id": order_id,
            "customer_id": rng.choice(ids),
            "order_ts": ts.strftime("%Y-%m-%dT%H:%M:%S"),
            "quantity": rng.randint(1, 5),
            "unit_price": f"{rng.randint(200, 9000) / 100:.2f}",
            "status": rng.choices(["placed", "shipped", "cancelled"], [80, 15, 5])[0],
            "ingested_at": ingested.strftime("%Y-%m-%dT%H:%M:%S"),
        }

    base = {1: 0, 2: 80, 3: 140}[batch]
    for i in range(count):
        ts = start + timedelta(seconds=rng.randint(0, span))
        rows.append(make(f"O{base + i + 1:05d}", ts, ts + timedelta(minutes=5)))

    if batch == 2:
        # Three late arrivals, all for C003, whose city changed on 2026-12-05.
        # Their business timestamp is November, so they must be reported against
        # the city C003 lived in when the order happened, not the current one.
        for i in range(3):
            row = make(f"O9{i + 1:04d}", datetime(2026, 11, 20, 10 + i, 30),
                       datetime(2026, 12, 16, 3, i))
            row["customer_id"] = "C003"
            rows.append(row)
        # Two corrections: same order_id as batch 1, later ingested_at, new amount.
        for j, (oid, cid) in enumerate([("O00007", "C021"), ("O00042", "C003")]):
            row = make(oid, datetime(2026, 11, 15 + j, 12, 0), datetime(2026, 12, 16, 4, j))
            row["customer_id"] = cid
            row["quantity"] = 9
            rows.append(row)
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows):>3} rows -> {path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rng = random.Random(SEED)
    cust = customers(rng)
    write_csv(out / "customers_batch_1.csv", cust)

    # Each export is a full snapshot of the customer table, and updated_at only
    # moves for rows that actually changed, which is how a real source behaves.
    batch_ts = {2: "2026-12-05T10:00:00", 3: "2026-12-15T10:00:00"}
    for batch in (2, 3):
        for cid, column, value in CHANGES[batch]:
            row = next(c for c in cust if c["customer_id"] == cid)
            row[column] = value
            row["updated_at"] = batch_ts[batch]
        write_csv(out / f"customers_batch_{batch}.csv", cust)

    for batch in (1, 2, 3):
        write_csv(out / f"orders_batch_{batch}.csv", orders(rng, batch, cust))


if __name__ == "__main__":
    main()
