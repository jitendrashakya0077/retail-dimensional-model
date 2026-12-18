-- Order fact, joined to the customer version that was valid when the order
-- happened, not to the customer as they are today.
--
-- The join is a range join on [valid_from, valid_to). That is the whole point
-- of Type 2: a customer who moved city in December must not retroactively move
-- the November orders with them.

with orders as (

    select * from {{ ref('stg_orders') }}

),

dim as (

    select * from {{ ref('dim_customers') }}

)

select
    o.order_id,
    o.customer_id,
    d.customer_sk,
    o.order_ts,
    cast(o.order_ts as date) as order_date,
    o.status as order_status,
    o.quantity,
    o.unit_price,
    cast(o.quantity * o.unit_price as decimal(12, 2)) as gross_amount,
    d.city as customer_city_at_order,
    d.segment as customer_segment_at_order,
    d.status as customer_status_at_order,
    o.ingested_at,
    o.is_late_arriving
from orders o
left join dim d
    on  d.customer_id = o.customer_id
    and o.order_ts >= d.valid_from
    and (d.valid_to is null or o.order_ts < d.valid_to)
