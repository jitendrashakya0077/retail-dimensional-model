{% snapshot customers_snapshot %}

{{
    config(
        target_schema='snapshots',
        unique_key='customer_id',
        strategy='timestamp',
        updated_at='updated_at',
    )
}}

-- The timestamp strategy is the right one here because the source gives us a
-- trustworthy updated_at that only moves when a row changes. If it did not, the
-- check strategy over an explicit column list would be the safer choice: it
-- costs a full comparison per run but does not depend on the source telling the
-- truth about when it changed.

select
    customer_id,
    email,
    full_name,
    city,
    segment,
    status,
    updated_at
from {{ ref('stg_customers') }}

{% endsnapshot %}
