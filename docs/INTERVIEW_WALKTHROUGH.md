# Interview walkthrough

Eight questions this project invites, the answer to give, and the trap to avoid.
Keep the numbers in your head: 30 customers become 36 versions, 185 raw orders
become 183 facts, 15 pytest tests, 22 dbt data tests.

---

### 1. "Why does a customer dimension need history at all?"

**Answer.** Because facts are reported against the customer as they were, not as
they are. If a customer moves from Jaipur to Indore in December and you only keep
the current row, every November order retroactively becomes an Indore order, and
last quarter's regional numbers change after the quarter closed. That is a
reporting bug nobody notices until a finance reconciliation fails.

**Trap.** Do not say "because it's a best practice". Say what breaks without it:
historical reports silently change.

---

### 2. "Why the timestamp strategy rather than check?"

**Answer.** The source gives an `updated_at` that only moves when the row
changes, so timestamp is cheap and exact. The `check` strategy compares an
explicit column list on every run: more expensive, but it does not trust the
source's timestamp. If `updated_at` came from a batch backfill or a trigger I did
not control, I would use `check`, because a timestamp that lies makes the
dimension quietly wrong rather than loudly wrong.

**Trap.** Do not claim timestamp is "better". It is cheaper and it is only
correct while the source timestamp is trustworthy.

---

### 3. "Walk me through how an order finds its customer version."

**Answer.** Range join on the business timestamp: `order_ts >= valid_from` and
`order_ts < valid_to or valid_to is null`. Half-open windows, so adjacent
versions cannot both match at the boundary. Then a test recomputes the expected
version independently with a correlated subquery and fails if the fact disagrees,
which catches the mistake of joining to the current row.

**Trap.** Do not say you join on `customer_id` and filter `is_current`. That is
the bug this project exists to demonstrate.

---

### 4. "An order arrives six weeks late. What happens?"

**Answer.** It lands in the raw layer with its own `ingested_at`, staging keeps
it because deduplication is by `order_id` and this is a new one, and the fact
joins on `order_ts`, so it resolves to the version that was valid in November.
The customer has since moved; the order still reports the old city. There is a
test for exactly this: three late orders, all resolving to Jaipur while the
customer's current city is Indore.

**Trap.** Do not describe late data as an ingestion problem. It is a modelling
problem: which timestamp you join on decides whether history survives.

---

### 5. "You change the snapshot logic. How do you rebuild it?"

**Answer.** Not by dropping the table and re-running the snapshot. That gives one
row per customer with every window open, because the snapshot reads current-state
staging and the history lives in the snapshot itself. Measured: 30 rows, 30 open.
The rebuild is a replay: reload the append-only landing zone batch by batch,
running the snapshot after each load, into a fresh database. `rebuild_snapshots.py`
does that and compares the result with the incremental build on every column: 36
rows, identical.

**Trap.** This is the question that separates people who have run a snapshot in
production from people who have read about them. Say the failure number out loud.

---

### 6. "How do you know the dimension is correct, beyond the pipeline passing?"

**Answer.** Four invariants, all as SQL tests that fail the build: exactly one
open version per customer, no overlapping windows, no gaps between windows, and
every fact resolves to the latest version whose window contains its timestamp.
Plus reconciliation: every staged order appears exactly once in the fact table at
the same total value. Those tests are true of any data, not just this dataset.

**Trap.** Do not list row counts as tests. Row counts break on real data and
prove nothing about correctness.

---

### 7. "What breaks at ten times the data?"

**Answer.** Three things. The range join gets expensive without a sort or index
on `(customer_id, valid_from)`, so I would materialise an as-of mapping per day
instead. The snapshot rebuild scales with the number of loads, so I would move to
an incremental SCD2 merge fed by CDC rather than replaying dbt snapshots.
And DuckDB is single node, so the fact table would move to a partitioned
warehouse table with `order_date` as the partition key.

**Trap.** Do not say "it scales fine". Name the specific operation that stops
scaling and what replaces it.

---

### 8. "What is wrong with this project?"

**Answer.** Four honest things. Orders older than the first version we observed
match no dimension row; a real warehouse needs an inferred pre-history version.
Hard deletes are not handled, so a customer removed from the export stays open
forever. The rebuild is a replay, which is correct but slow. And the
late-arrival threshold is a classification, not an SLA, so it does not enforce
anything.

**Trap.** Do not defend the design. Being able to list its limits is the thing
being tested.

---

### If they ask you to change something live

The three changes worth being able to make quickly:

1. Add a column to the dimension and a test that it never goes null.
2. Switch the snapshot to `check` strategy on an explicit column list, and
   explain what changes about correctness and cost.
3. Make `fct_orders` incremental, partitioned by `order_date`, with a
   `unique_key` on `order_id`, and explain why the lookback window has to be at
   least as long as your worst late arrival.
