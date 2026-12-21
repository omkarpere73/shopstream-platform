-- Current state: newest change per customer, then drop customers whose newest
-- change is a delete. Order matters: rank FIRST, filter deletes AFTER.
select
    customer_id,
    full_name,
    email,
    phone,
    address,
    city,
    state,
    created_at,
    updated_at,
    change_id,
    change_time
from {{ ref('stg_customer_changes') }}
where true
qualify row_number() over (
    partition by customer_id
    order by change_time desc, change_id desc
) = 1
and op != 'delete'
