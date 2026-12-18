-- A version must be closed exactly when the next one opens. A gap is worse than
-- an overlap: facts that land in the gap match no version and quietly vanish
-- from any inner join.

with ordered as (

    select
        customer_id,
        customer_sk,
        valid_from,
        valid_to,
        lead(valid_from) over (partition by customer_id order by valid_from) as next_valid_from
    from {{ ref('dim_customers') }}

)

select *
from ordered
where next_valid_from is not null
  and valid_to is distinct from next_valid_from
