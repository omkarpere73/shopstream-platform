# ADR-010: Pub/Sub to Spark connector: try the open-source connector first, with a time-box and fallbacks
- Status: accepted
- Date: 2026-12-07

## Context
The streaming job must read the clickstream from Pub/Sub (guide 9.1 stage 1). Google's own Spark connector, as far as I could find on 7 Dec 2026, covers Pub/Sub Lite, whose docs target Spark 2.4 and 3.x. My earlier notes say Lite is closed to new customers; I did not re-check that today. The one open-source connector I found for regular Pub/Sub is juarezr/spark-streaming-google-pubsub. Its page lists Spark 4.0 to 4.3 on Scala 2.13 (version 1.0.0) and says it reads with format("google-pubsub"). By default it acknowledges messages after the micro-batch commits, which is at-least-once delivery. Cluster image 3.0 runs Spark 4.1.2 on Scala 2.13 (Dataproc 3.0.x release table).

Not verified: who maintains the connector, its licence, how widely it is used, its jar size, and whether it works on image 3.0 on a real cluster. I found no official Google connector for regular Pub/Sub on Spark 4.x.

## Options considered
| Option | Pros | Cons |
|---|---|---|
| Open-source connector (juarezr) | Reads Pub/Sub directly; Spark 4.x and Scala 2.13 listed; no extra service to run | Third-party code on my cluster; maintainer, licence and cluster behaviour unverified; at-least-once only |
| Kafka-compatible bridge | Spark's Kafka source is mature and widely used | One more service to run and pay for; not priced; more moving parts than the project needs |
| Pub/Sub to files in GCS, then Spark reads the files | No third-party connector; files are cheap and replayable; the drills still work | Higher latency (the guide wants under 60 s at p95); whether Pub/Sub can write the files itself is not verified; I may have to write a small writer |
| Pub/Sub Lite connector | Official Google connector | Lite does not fit regular Pub/Sub topics and, per my notes, is closed to new customers |

## Decision
Try the open-source connector first, with a time-box of 2 working days, as the guide advises. The biggest reason: it is the only path that keeps the simple design (Pub/Sub straight into Spark) with no extra service and no extra cost.

The time-box ends early and I fall back if any of these happen: the connector will not run on image 3.0 on a real cluster, its licence is not permissive, or it cannot read my subscription reliably in a restart test. Fallback order: Pub/Sub to GCS files first (cheapest), then a Kafka-compatible bridge only if the latency target cannot be met. I pin one exact connector version, record where the jar came from and its checksum, and write the result in the weekly log.

## Consequences
- Delivery is at-least-once. The same message can come back after a crash. Results are exactly-once only because the sink is idempotent: a MERGE on event_id, plus Spark checkpoints. The restart test compares counts with the simulator's ground-truth log to prove it.
- The connector reads a subscription, not a topic. My Terraform subscription never expires and keeps messages for 7 days, so a restart between demo sessions loses nothing (the ttl behaviour is not verified until apply).
- There is no topic schema, on purpose, so malformed test messages reach Spark and land in the dead-letter sink (ADR-008).
- Harder: a third-party dependency on the cluster. I must read its licence and source before use, and keep the version pinned.
- Harder: the first real check costs cluster minutes, so I test everything locally first (ticket #77) and run on the cluster once, prepared.
- Revisit: at the end of the 2-day time-box, and again if the connector is abandoned or Google ships an official one.
