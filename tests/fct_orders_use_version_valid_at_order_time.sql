-- The point-in-time join is only correct if each order matched the *latest*
-- version whose window contains the order timestamp. This test recomputes that
-- version independently and fails on any disagreement, including the easy
-- mistake of joining to the current version instead.

with expected as (

    select
        f.order_id,
        f.customer_sk as actual_sk,
        (
            select d.customer_sk
            from {{ ref('dim_customers') }} d
            where d.customer_id = f.customer_id
              and d.valid_from <= f.order_ts
            order by d.valid_from desc
            limit 1
        ) as expected_sk
    from {{ ref('fct_orders') }} f
    where f.customer_sk is not null

)

select *
from expected
where actual_sk <> expected_sk
