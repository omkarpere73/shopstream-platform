{{ config(materialized='view') }}

-- One place that knows the raw shape of the change log.
-- Delete rows have row = NULL, so every attribute is NULL on a delete.
select
    change_id,
    change_time,
    `key`            as customer_id,
    op,
    `row`.full_name  as full_name,   -- PII (high)
    `row`.email      as email,       -- PII (high)
    `row`.phone      as phone,       -- PII (high)
    `row`.address    as address,     -- PII (high)
    `row`.city       as city,
    `row`.state      as state,
    `row`.created_at as created_at,
    `row`.updated_at as updated_at
from {{ source('cdc', 'seed_customer_changes') }}
