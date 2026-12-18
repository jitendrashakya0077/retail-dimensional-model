-- Every order must resolve to a customer version. A null customer_sk means the
-- order predates the first version we ever saw, which the range join cannot
-- match. With this data it must be zero; in a real warehouse it is exactly the
-- case that needs an inferred pre-history row.

select order_id, customer_id, order_ts
from {{ ref('fct_orders') }}
where customer_sk is null
