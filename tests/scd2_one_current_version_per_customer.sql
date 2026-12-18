-- A Type 2 dimension must have exactly one open version per business key.
-- Two current rows means every downstream join silently fans out.

select
    customer_id,
    count(*) as current_versions
from {{ ref('dim_customers') }}
where is_current
group by 1
having count(*) <> 1
