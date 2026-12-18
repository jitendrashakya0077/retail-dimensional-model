# Retail dimensional model: Type 2 customers, late facts, rebuildable history

A dbt project over synthetic retail order data. The interesting part is not the
pipeline, it is that the customer dimension keeps its history and the order fact
is matched to the version of the customer that was true when the order happened.

Most tutorials declare a slowly changing dimension and stop. This one shows the
dimension working: a customer who moves city three times has three rows with
non-overlapping windows, an order placed in November still reports the November
city after the customer moves in December, and a late-arriving order does the
same thing. There is a test for each of those claims, and a rebuild path that is
checked against the incremental build row for row.

```
data/raw/*.csv          scripts/generate_data.py, seeded, invented data
    |
    v
raw.customers/orders    scripts/load_raw.py, append-only, every batch kept
    |
    v
staging.stg_customers   current state per customer (dedupe by updated_at)
staging.stg_orders      current state per order (dedupe by ingested_at)
    |
    v
snapshots.customers_snapshot    dbt snapshot, timestamp strategy, Type 2
    |
    v
marts.dim_customers     versioned dimension, [valid_from, valid_to)
marts.fct_orders        order fact, range-joined to the valid version
```

## Run it

```
pip install -r requirements.txt
python scripts/run_demo.py
```

That generates the data, lands three load batches, runs `dbt build` after each,
and prints the evidence. It takes about a minute on a laptop and needs nothing
but Python. Or `./run_demo.sh` if you want the dependencies installed too.

```
pytest -q          # 15 tests, each one drives dbt end to end in a temp directory
dbt build          # 27 nodes: 1 snapshot, 2 views, 2 tables, 22 data tests
```

## What the demo prints

```
== customers with more than one version
customer_id  versions  current
C003         3         1
C007         3         1
C012         2         1
C021         2         1

== C003 history (moved Jaipur -> Pune -> Indore)
city    segment  status  valid_from           valid_to             is_current
Jaipur  smb      active  2026-11-01 09:00:00  2026-12-05 10:00:00  False
Pune    smb      active  2026-12-05 10:00:00  2026-12-15 10:00:00  False
Indore  smb      active  2026-12-15 10:00:00  None                 True

== late-arriving orders: matched to the version valid at order time
order_id  order_ts             city at order time  current city
O90001    2026-11-20 10:30:00  Jaipur              Indore
O90002    2026-11-20 11:30:00  Jaipur              Indore
O90003    2026-11-20 12:30:00  Jaipur              Indore

== totals
fact rows  staged orders  dimension rows  raw order rows
183        183            36              185
```

185 raw order rows become 183 facts because two orders were corrected: same
`order_id`, later `ingested_at`, new quantity. 30 customers become 36 dimension
rows because six attributes changed across the later batches.

## Design decisions and what each one costs

### Type 2 with `dbt snapshot`, timestamp strategy

The source gives a trustworthy `updated_at` that only moves when a row changes,
so the timestamp strategy is enough: dbt compares the source `updated_at` with
the open version's `dbt_valid_from` and closes and opens versions for you.

The alternative is the `check` strategy over an explicit column list. It costs a
full row comparison on every run but does not depend on the source telling the
truth about when it changed. If `updated_at` were maintained by a trigger that
sometimes lies, or backfilled by a batch job, `check` would be the safer choice.
That tradeoff is the reason the snapshot file says which strategy it uses and
why, rather than leaving it as folklore.

Cost of this design: one extra row per attribute change, and every downstream
query has to decide whether it wants current state or as-of state. That second
cost is the one people underestimate.

### History lives in the snapshot, so a rebuild is a replay

This is the decision worth arguing about in an interview.

The snapshot reads `stg_customers`, which is current state only. Drop the
snapshot table and run the snapshot again and you get a flat dimension: one row
per customer, every window open, all history gone. Measured in this repo:

```
dropping the snapshot table and re-running it once gives 30 rows, 30 of them open
```

So `scripts/rebuild_snapshots.py` rebuilds the honest way: replay the immutable
landing zone one load at a time, running the snapshot after each load, into a
separate database. It then compares the result with the incremental snapshot on
every column:

```
incremental snapshot: 36 rows
rebuilt snapshot:     36 rows
identical: 36 rows match on every column
```

Why this works: the raw layer is append-only, every extract batch is kept, and
the landing zone is the thing you can always replay. If the raw layer had been
overwritten by each load, no rebuild would be possible at all, which is the real
reason to keep it append-only.

Cost: a rebuild is O(number of loads), not O(rows). At a few hundred loads that
is fine. At ten thousand loads you would not replay dbt snapshots; you would
write the SCD2 merge yourself as an incremental model over the change history,
or use a table format that keeps versions (see the last section).

### Point-in-time range join on `[valid_from, valid_to)`

```sql
left join dim_customers d
    on  d.customer_id = o.customer_id
    and o.order_ts >= d.valid_from
    and (d.valid_to is null or o.order_ts < d.valid_to)
```

Half-open windows, so a row that closes at 10:00 and the next that opens at
10:00 never both match. The join is on business time (`order_ts`), not ingestion
time, which is what makes late data behave.

The common mistake is joining on `customer_id` and taking the current row. It
passes every test written against recent data and quietly rewrites history for
everything older.

Cost: a range join is more expensive than an equality join, and it needs an
index or a sort on `(customer_id, valid_from)` to stay fast. On DuckDB it is
fine at this size. On a warehouse with a billion facts you would pre-join or
materialise the as-of mapping.

### Surrogate key is `customer_id || valid_from`

Deterministic, stable across rebuilds, and needs no sequence table. The downside
is that it is a string, which is wider than an integer key and slower to join.
A sequence or hash would be smaller; a deterministic key means the rebuild in
this repo can be compared row for row, which is worth more here than the bytes.

### Two timestamps on every order: `order_ts` and `ingested_at`

`order_ts` is when the order happened, `ingested_at` is when we received the
row. Deduplication uses `ingested_at` (latest correction wins), the dimension
join uses `order_ts` (what was true then), and `is_late_arriving` is derived from
the gap between them. Collapsing those two into one timestamp is the mistake
that makes late data unfixable later.

### Append-only raw, dedupe in staging

`raw.customers` and `raw.orders` keep every load. If the dedupe logic is wrong,
you fix the model and rerun; you do not go asking for a re-export. Cost: raw
storage grows with every batch, and a full customer export per day is a lot of
repeated rows. A real warehouse would land only changed rows from CDC and keep
the full exports as the reconciliation source.

### Tests are invariants, not row counts

The 22 data tests are mostly structural claims that must hold for any data:

- `scd2_one_current_version_per_customer`: exactly one open version per customer
- `scd2_no_overlapping_versions`: no point in time belongs to two versions
- `scd2_no_gaps_between_versions`: each version closes exactly when the next opens
- `fct_orders_use_version_valid_at_order_time`: recomputes the correct version
  independently and fails on any disagreement
- `fct_orders_covers_every_order` and `fct_orders_amounts_reconcile`: nothing is
  dropped or double counted between staging and the fact
- `fct_orders_match_a_dimension_version`: no fact has a null dimension key

Row-count assertions are deliberately absent from the model tests, because they
break the moment the data changes. The counts live in the pytest suite, where
they are assertions about this generated dataset.

## What is deliberately imperfect

- **No pre-history row.** An order older than the first version we ever saw
  matches no dimension row. `fct_orders_match_a_dimension_version` catches it,
  and with this data it is zero, because every customer exists before any order.
  A real warehouse needs an inferred "unknown before first observation" version.
- **No hard deletes.** `invalidate_hard_deletes` is off. A customer that
  disappears from the export stays open forever. Turning it on is one config
  line, but it also closes versions on a partial export, which is worse.
- **Rebuild cost grows with load count**, as described above.
- **DuckDB, single node.** No concurrency story, no permissions, no incremental
  materialisation of the fact table.
- **The late-arrival threshold (24h) is a config var, not a real SLA.** It
  classifies; it does not enforce anything.
- **No orchestration.** There is no scheduler here, no dependency on an upstream
  job, no alerting. That belongs in the orchestrator, not in dbt.

## At ten times the data

- Snapshot the customers incrementally from CDC rather than a daily full export,
  and write the Type 2 merge as an incremental model instead of replaying dbt
  snapshots.
- Partition `fct_orders` by `order_date` and keep the as-of join as a
  materialised mapping table refreshed per day.
- Replace DuckDB with a warehouse that does partition pruning and has a real
  range-join plan, and put the tests in a nightly job with alerting on failure.
- Keep the singular invariant tests exactly as they are. They are cheap and they
  are the ones that catch a bad deploy.

## Layout

```
dbt_project.yml, profiles.yml      project config, DuckDB target
snapshots/customers_snapshot.sql   the Type 2 mechanism
models/staging/                    dedupe, current state, source definitions
models/marts/                      dim_customers, fct_orders, generic tests
tests/*.sql                        singular invariant tests
scripts/generate_data.py           seeded synthetic extracts
scripts/load_raw.py                append-only loader
scripts/rebuild_snapshots.py       replay rebuild plus comparison
scripts/run_demo.py                the demo above
integration_tests/                 pytest suite that drives dbt end to end
.github/workflows/ci.yml           install, pytest, demo
```

Data is invented and generated locally. Nothing here comes from a real company,
a real customer, or anyone else's repository.
