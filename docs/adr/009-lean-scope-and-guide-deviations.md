# ADR-009: Lean scope and deliberate deviations from the guide
- Status: accepted
- Date: 2026-12-04

## Context
The free trial credit ends about 21 Jan 2027, about 48 days after this decision. I work about 4 hours a day, 6 days a week. The guide assumes 8 weeks of steady work and a full scope. I also use a limited number of mentor messages per ticket. The core path (streaming, dbt, Airflow, CI/CD, tests, runbook) must not be cut. Every deviation from the guide is written here so it is not hidden, and I say it openly in interviews.

## Options considered
| Option | Pros | Cons |
|---|---|---|
| Follow the full guide | Matches the guide and its definition of done | Does not fit the trial window and my message budget; risk of an unfinished project |
| Lean scope with every cut recorded | Fits the window; keeps the core path; honest | The result is smaller than the guide; some interview stories are missing |
| Cut harder (drop CDC or governance) | Even more time | Loses the CDC and PII stories that interviews ask about |

## Decision
Lean scope, with these records.

Kept:
- Streaming: Pub/Sub, Spark, dedupe, watermark, dead letter, Bronze and Silver Iceberg, restart test. Windowed streaming funnel aggregates only if time is left; fct_events_funnel_hourly is still built by dbt over Silver.
- CDC: Datastream, customers and orders only; SCD2 dim_customer in dbt.
- Batch: FX job (done) and one Spark lab, the skew lab.
- Orchestration: FX DAG (done), dbt DAG, backfill DAG, one hourly freshness check.
- Governance: policy tags with a masked-vs-raw demo; data contracts validated in CI.
- Drills 1 and 2 of the guide: kill the streaming job, send 1,000 malformed events.
- Looker Studio dashboard and a prod environment in a cheap form (see below).

Cut from the guide:
- Payments, order_items and products tables in the order generator and CDC
- Small-files lab and the silver_compaction_daily DAG
- streaming_job_watchdog DAG (the restart drill is done by hand)
- Dataplex scans and lineage (guide cut order: Dataplex extras first)
- Schema-evolution demo (coupon_code)
- Drills 5, 6 and 7 of the guide's list
- Debezium (guide cut order)
- 30-day backfill reduced to 7 days. Guide requirement F6 says 30. I say this openly.

Stretch, not committed: drills 3 and 4 (break a DAG task midway; delete a Silver partition and restore it with the backfill DAG). The guide says never to cut them. They are free and local, so they come back if Block 5 has time.

Dashboard owner split: I own the Gold tables, the SQL, the table contract, access rules and explaining every number. A friend (UI/UX designer) owns layout, charts, colours, filters and labels. He gets read-only access to the Gold dataset only. The tool stays Looker Studio. Not started until I ask. README and interviews say: I built the platform and Gold tables; a friend designed the dashboard layout.

Prod split (shape, not priced): always on are the BigQuery Gold datasets, the dashboard, the FX batch path and a scheduled dbt build. Demo windows only: the streaming Spark cluster, Datastream and Cloud SQL, switched on and off with Terraform and teardown scripts. If the FX path moves from Composer to Cloud Scheduler plus Cloud Run jobs (guide 20.1 fallback), ADR-005 needs an amendment.

Option B, a continuously refreshing funnel after the trial, is a wish with a decision gate, not a plan. It needs an always-on streaming cluster and a host that keeps running the simulator, which the guide does not have. Nothing is priced yet. Gate: in Block 2 I read the official Mumbai INR pricing pages, then choose between B and option A (the dashboard shows the last demo run with a "last refreshed" label).

## Consequences
- Easier: the plan fits about 41 working days with a buffer; the core path is protected.
- Harder: cutting order_items and products conflicts with guide 8.4 (fct_orders is defined at order-item grain; dim_product comes from the products table). Open decision for Block 3: define fct_orders at order grain and generate dim_product from the clickstream product_id, or add the tables back.
- Harder: payments is cut, so refunds in fct_daily_revenue must come from the refunded order status. Open decision for Block 3.
- Harder: with no compaction job, the streaming trigger of 30 seconds will leave many small files. I will measure and write down the file count, but I will not fix it.
- Harder: guide definition of done items for the cut parts are not met. The README lists them as out of scope.
- Not verified: Datastream and Composer prices in INR, Dataproc Serverless in asia-south1, the Pub/Sub Spark connector, the IAM roles Looker Studio needs, and whether Looker Studio itself is free.
- Revisit: after Block 2 (the INR pricing gate) and at the start of Block 5 (drills 3 and 4).

## Amendment (8 Dec 2026): price gate dropped
- Owner decision: time matters more than credit. The trial credit was intact on 3 Dec (INR 28,796.63 of INR 28,797), so work no longer waits for INR price reading before creating paid resources.
- This replaces the decision gate for option B: costs are now read from Billing after the fact, not estimated before. The choice between option A (the dashboard shows the last demo run with a "last refreshed" label) and option B (a continuously refreshing funnel after the trial) will be made later with real Billing numbers.
- Still applies: tear down expensive resources at the end of each session (make teardown-dev), read Billing once a day, and keep the budget alerts. Nothing always-on is left running overnight.
- Risk accepted: an always-on cluster or Cloud SQL instance can burn credit quickly. Teardown and the daily Billing reading are the control.
- Not verified: the Mumbai prices for Dataproc, Cloud SQL, Datastream and Composer.

## Amendment (10 Dec 2026): deadline and scope cuts agreed on 9 Dec
- Owner decision: the whole project finishes by 5 Jan 2027, well before the trial ends (about 21 Jan). About 23 working days were left on 9 Dec at 4 to 5 hours a day. There are no buffer days.
- Calendar (working days, a plan, not measured): streaming until about 15 Dec; CDC and dbt until about 23 Dec; quality and CI/CD until about 30 Dec; hardening, backfill, README and demo until 5 Jan.
- Failure drills: 4 are now committed, not 2 plus 2 stretch. Kill the streaming job; send 1,000 malformed events; break a DAG task midway; delete a Silver partition and restore it with the backfill DAG. Drills 5, 6 and 7 stay cut.
- Unchanged and confirmed: Dataplex scans and lineage stay cut (policy tags with masking, dbt tests and the Airflow freshness check stay); the backfill is 7 days, not 30, and I say so openly; the friend lays out the Looker dashboard.
- Cut order if I slip: first the prod run through CD, then Looker polish. Tests, CI, the runbook and the 4 drills are never cut.
- Update on a Consequences item: the Pub/Sub Spark connector is now verified on a real Dataproc cluster (ADR-010 amendment of 10 Dec).
