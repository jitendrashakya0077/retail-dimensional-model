-- Validity windows must not overlap: no point in time can belong to two versions.

select
    a.customer_id,
    a.customer_sk as version_a,
    b.customer_sk as version_b
from {{ ref('dim_customers') }} a
join {{ ref('dim_customers') }} b
    on  a.customer_id = b.customer_id
    and a.customer_sk < b.customer_sk
where a.valid_from < coalesce(b.valid_to, timestamp '9999-12-31')
  and b.valid_from < coalesce(a.valid_to, timestamp '9999-12-31')
