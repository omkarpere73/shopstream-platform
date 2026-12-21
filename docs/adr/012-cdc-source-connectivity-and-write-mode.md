# ADR-012: CDC source connectivity, naming, secrets and write mode

## Context

Ticket #104 prepares Cloud SQL Postgres and Datastream (ADR-003) as Terraform modules that are
off by default. Four choices are not obvious: how Datastream reaches the database, what the
instance is called, where the passwords live, and which BigQuery write mode to use.
Facts below come from the Datastream and Cloud SQL docs read on 12 Dec 2026.

## Options considered

| Choice | Options | Notes |
|---|---|---|
| Connectivity | IP allowlist; forward SSH tunnel; private connectivity | The allowlist is the cheapest. The docs say the source is exposed on a public IP and the connection is not encrypted unless SSL is set up |
| Instance name | Fixed name; random suffix | The docs disagree on whether a deleted name can be reused at once. A suffix works under both rules |
| Passwords | Random in Terraform state; Secret Manager | Guide section 7.3 says Secret Manager only. State is the cheaper path |
| Write mode | Merge; append-only | Merge keeps no history of changes. Append-only keeps every change event, and the docs warn that rapid back-to-back changes to large-object (LOB, TOAST) columns can be missed |

## Decision

- IP allowlist for the five Datastream Mumbai addresses plus my own address, passed at apply time and never committed. Simulated data only, so the unencrypted Datastream hop is accepted for dev.
- Random suffix on the instance name.
- Generated passwords in Terraform state, read by scripts through terraform output. This is a deviation from guide 7.3; the state bucket is private to this project. Moving to Secret Manager is a hardening item.
- Merge mode with a 60 s staleness limit (a starting guess for goal G3, to be measured). This follows the guide and ADR-003.

## Consequences

- Cloud SQL and Datastream exist only during a session. The modules cost nothing while off.
- dim_customer (SCD2) will come from dbt snapshots over the merged table. A snapshot sees the state at each run, so two changes between runs collapse into one. The history of address changes is therefore only as fine as the snapshot schedule.
- Snapshots keep old values, including PII, after a source delete. The GDPR-style deletion story needs a decision in the governance block.
- Not verified yet: the price of Cloud SQL and Datastream in Mumbai, whether logical decoding works on this tier, whether the Datastream service agent can write to bronze_cdc without extra roles, and the real lag against goal G3.

## Amendment 16 Dec 2026

Datastream validates the credentials when a connection profile is created, so the profiles are
created in the same phase as the stream, after the database users exist and a login test as the
datastream user has passed. Observed in the first session (see the weekly log postmortem).
