-- Fails (returns rows) if a customer whose newest change is a delete is still in customers_current.
with latest as (
    select customer_id, op
    from {{ ref('stg_customer_changes') }}
    where true
    qualify row_number() over (
        partition by customer_id order by change_time desc, change_id desc
    ) = 1
)
select c.customer_id
from {{ ref('customers_current') }} c
join latest l using (customer_id)
where l.op = 'delete'
