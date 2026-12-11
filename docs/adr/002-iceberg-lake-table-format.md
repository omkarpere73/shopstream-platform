# ADR-002: Apache Iceberg as the lake table format
- Status: accepted
- Date: 2026-10-27

## Context
Bronze and Silver event tables live on Cloud Storage and are written by Spark Structured Streaming every 30 seconds, while other jobs read them and compaction rewrites them. I need safe concurrent writes, MERGE for idempotent upserts, replay and backfill, schema evolution (coupon_code in schema_version 3) and a fix for small files.

## Options considered
| Option | Pros | Cons |
|---|---|---|
| Plain Parquet in folders | Simplest; every engine reads it | No table-level commit, so readers can see half-written data; no MERGE; schema changes and small-file fixes are manual |
| Delta Lake | ACID, MERGE, time travel; mature Spark support | Not checked for BigQuery integration in this project; I did not verify the Google docs for it |
| Apache Iceberg | ACID commits, MERGE, time travel, schema evolution, compaction procedures (rewrite_data_files, expire_snapshots); open format read by Spark and BigQuery | Needs a catalog and the right Iceberg runtime version; Google docs mark parts of the BigQuery integration as preview |

## Decision
Iceberg for Bronze and Silver event tables on Cloud Storage. The biggest reason: Spark writes the tables and BigQuery can read Iceberg tables that open source engines create, so one table serves both the streaming path and the warehouse.

## Consequences
- Easier: replay and backfill with MERGE on event_id; time travel for debugging; schema evolution without rewriting data; compaction fixes small files.
- Harder: I must pick and pin the Iceberg runtime version and the catalog type, and run compaction and snapshot expiry as a daily job (Week 4).
- Not yet verified: the exact Spark catalog config, BigQuery reading these tables, preview status, and asia-south1 support (Week 3). Fallback from the guide: export Silver to native BigQuery tables and record it in an ADR.
- Revisit: end of Week 3 after the first Bronze write and BigQuery read.

## Amendment (11 Dec 2026): catalog, version and the first write (#98)
- Catalog: one Hadoop catalog per layer (bronze, silver, deadletter), warehouse gs://BUCKET/lake in each layer's bucket. Reason: image 3.0 does not support BigQuery Metastore, BigLake Metastore or Dataproc Metastore with Hive 4.2, and a Hadoop catalog needs no extra service.
- Risk, accepted: Iceberg's docs say a Hadoop catalog needs a file system with atomic rename and that concurrent writes are not safe on a local FS or S3. They say nothing about GCS (not verified). Rule: one writer per table at a time. The streaming job is the only writer while it runs; the backfill DAG may write Silver only while streaming is stopped. A REST catalog would allow concurrent writers but is one more service to run; not worth it before 5 Jan.
- Version: Iceberg 1.11.0 everywhere. On Dataproc it comes from the ICEBERG optional component of image 3.0 (no jar submitted); locally from iceberg-spark-runtime-4.1_2.13:1.11.0.
- Catalog cache disabled (cache-enabled=false). A streaming query writes from a cloned Spark session with its own catalog; with the default cache another session kept reading an old, empty snapshot (found by two failing tests in #98).
- Measured in a local smoke test: a MERGE that inserts nothing still commits a snapshot. The sink skips empty input, so an empty micro-batch adds no snapshot (unit test).
- First write on the cluster (run-20261211T132705Z, namespace s20261211132705): Bronze 1019, Silver 993, dead letter 7, all equal to the simulator's ground truth; 1 snapshot per table.
- Still open: BigQuery reading these tables (dbt block). The guide's fallback stays: export Silver to native BigQuery tables. Compaction stays cut (ADR-009).
