-- One row per order_id, using the most recently ingested version of the order.
--
-- Corrections arrive as a second row with the same order_id and a later
-- ingested_at, so the dedupe key is order_id and the tie-break is ingestion
-- order, not business time.

with source as (

    select * from {{ source('raw', 'orders') }}

),

ranked as (

    select
        order_id,
        customer_id,
        order_ts,
        quantity,
        unit_price,
        status,
        ingested_at,
        _loaded_at,
        row_number() over (
            partition by order_id
            order by ingested_at desc, _loaded_at desc
        ) as _rn
    from source

)

select
    order_id,
    customer_id,
    order_ts,
    quantity,
    unit_price,
    status,
    ingested_at,
    _loaded_at,
    ingested_at > order_ts + interval {{ var('late_arrival_hours') }} hour as is_late_arriving
from ranked
where _rn = 1
