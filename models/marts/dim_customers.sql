-- Type 2 customer dimension: one row per version of a customer, with the
-- half-open validity window [valid_from, valid_to). The current version has a
-- null valid_to.

with snapshot as (

    select * from {{ ref('customers_snapshot') }}

)

select
    customer_id || '|' || cast(dbt_valid_from as varchar) as customer_sk,
    customer_id,
    email,
    full_name,
    city,
    segment,
    status,
    cast(dbt_valid_from as timestamp) as valid_from,
    cast(dbt_valid_to as timestamp) as valid_to,
    dbt_valid_to is null as is_current,
    cast(dbt_updated_at as timestamp) as source_updated_at
from snapshot
