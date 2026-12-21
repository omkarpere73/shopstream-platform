# ADR 010: Build the SCD2 customer dimension from the change log, not a dbt snapshot

## Context
The guide says to use a dbt snapshot for `dim_customer`. A snapshot only records state at the moments it runs.
Run once on a seed change log, it produces one version per customer and no history.

## Options considered
1. dbt snapshot (check strategy): standard, but no history until it has run repeatedly over time.
2. Build versions from the change log with window functions (`LAG`, running `SUM`, `LEAD`).

## Decision
Option 2. A new version starts when the address (address, city, state) changes or after a delete.
`valid_to` is the next version's `valid_from`. Delete rows end a version and produce no row.

## Consequences
- Full history is available immediately and is deterministic: the same log always gives the same dimension.
- Needs a complete, ordered change log. Out-of-order arrival is handled by ordering on `change_time`, `change_id`.
- Deviates from the guide. A snapshot can be added later on top of the real Datastream table.
- Gold exposes only city and state, never raw address, email or phone.
