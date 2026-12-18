-- Current state of each customer: the newest export row wins.
--
-- This view is what the snapshot reads. It deliberately collapses history,
-- because the snapshot is the thing that owns history. Rebuilding the snapshot
-- from this view is impossible by construction, which is why
-- scripts/rebuild_snapshots.py replays the loads instead (see README).

with source as (

    select * from {{ source('raw', 'customers') }}

),

ranked as (

    select
        customer_id,
        email,
        full_name,
        city,
        segment,
        status,
        updated_at,
        _loaded_at,
        row_number() over (
            partition by customer_id
            order by updated_at desc, _loaded_at desc
        ) as _rn
    from source

)

select
    customer_id,
    email,
    full_name,
    city,
    segment,
    status,
    updated_at,
    _loaded_at
from ranked
where _rn = 1
