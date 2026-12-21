-- Fails if a deleted customer still has a current version in dim_customer.
select d.customer_id
from {{ ref('dim_customer') }} d
left join {{ ref('customers_current') }} c using (customer_id)
where d.is_current and c.customer_id is null
