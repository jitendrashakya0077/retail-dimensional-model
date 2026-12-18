-- No order may be lost between staging and the fact table.

select o.order_id
from {{ ref('stg_orders') }} o
left join {{ ref('fct_orders') }} f on f.order_id = o.order_id
where f.order_id is null
