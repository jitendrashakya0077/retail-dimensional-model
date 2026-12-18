-- The fact table must account for every staged order exactly once, at the same
-- total value. This is the cheap version of a reconciliation control.

with staged as (

    select count(*) as row_count, sum(quantity * unit_price) as total
    from {{ ref('stg_orders') }}

),

modelled as (

    select count(*) as row_count, sum(gross_amount) as total
    from {{ ref('fct_orders') }}

)

select s.row_count as staged_rows, m.row_count as modelled_rows,
       s.total as staged_total, m.total as modelled_total
from staged s, modelled m
where s.row_count <> m.row_count
   or s.total is distinct from m.total
