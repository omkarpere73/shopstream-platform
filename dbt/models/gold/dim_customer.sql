-- SCD Type 2 built straight from the change log (see docs/adr/013).
-- A new version starts when the address changes, or after a delete.
-- Only city and state are exposed (guide section 8.5: no raw PII in Gold).
with changes as (
    select
        customer_id,
        change_id,
        change_time,
        op,
        address,
        city,
        state,
        to_json_string(struct(address, city, state)) as addr_key
    from {{ ref('stg_customer_changes') }}
),

flagged as (
    select
        *,
        case
            when op = 'delete' then 1
            when lag(op) over w is null then 1
            when lag(op) over w = 'delete' then 1
            when addr_key != lag(addr_key) over w then 1
            else 0
        end as starts_version
    from changes
    window w as (partition by customer_id order by change_time, change_id)
),

numbered as (
    select
        *,
        sum(starts_version) over (
            partition by customer_id order by change_time, change_id
        ) as version_no
    from flagged
),

versions as (
    select
        customer_id,
        version_no,
        min(change_time)       as valid_from,
        logical_or(op = 'delete') as is_delete,
        any_value(city)        as city,
        any_value(state)       as state
    from numbered
    group by customer_id, version_no
),

ended as (
    select
        *,
        lead(valid_from) over (partition by customer_id order by version_no) as valid_to
    from versions
)

select
    customer_id,
    version_no,
    city,
    state,
    valid_from,
    valid_to,
    valid_to is null as is_current
from ended
where not is_delete
