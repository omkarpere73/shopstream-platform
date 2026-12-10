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

## Amendment (8 Dec 2026): spike result
- Version: the README install table says 1.0.0, but Ivy found no 1.0.0 for the _2.13 artifact on Maven Central or spark-packages. I read the version list from Maven Central's own metadata file and used the release version. The version that actually resolved is 1.0.1 (read from the Spark jar cache). This is the pinned version. It counted as one version mismatch, not a connector failure.
- Result on a local Pub/Sub emulator in Docker, Spark 4.1.2, JDK 21: the connector loaded, read the subscription and returned the columns body (binary), messageid and publishtime. One micro-batch of 42 messages went through split_messages: 40 valid, 2 dead letter. This matches the 40 good and 2 malformed messages I published. The Pub/Sub source needs one cast, CAST(body AS STRING), to feed the existing job.
- Licence: GPL-3.0, as listed on the Scaladex page I read on 8 Dec 2026. Decision: accepted for private run-time use. I fetch it with --packages on my own cluster and do not copy or distribute it. This is not legal advice. For an employer's product I would ask legal first. If GPL is not acceptable, the fallback (Pub/Sub to GCS files) stays.
- Adoption risk: the page showed 1 contributor, no stars, no forks and no dependents. A single maintainer. The pinned version and the fallback are the mitigation.
- Open, not verified: after the run, a pull of at most 5 messages returned 5, so at least 5 messages were still on the subscription (the true number is unknown). The README says the connector acknowledges after the next gather, so the last batch may stay unacknowledged when a query ends. This is safe with dedupe on event_id. It must be measured in the restart test.
- Not tested yet: the connector on a real Dataproc image 3.0 cluster, with the real subscription and the cluster service account.
- Time-box: not exhausted. The fallback order is unchanged.

## Amendment (10 Dec 2026): result on a real Dataproc cluster
- The connector (1.0.1) works on a single-node Dataproc cluster, image 3.0-debian13 (Spark 4.1.2), with the real topic and subscription. Run run-20261210T193051Z: 1019 messages published, 993 valid rows (993 distinct event_id) and 7 dead-letter rows, as the simulator's ground truth predicts.
- Submit: gcloud dataproc jobs submit pyspark with --properties spark.jars.packages=<connector> and the streaming folder shipped as a zip with --py-files.
- Network: image 2.2 and later give nodes internal IPs only by default. Those reach Google APIs but not Maven Central, so dev nodes get external IPs. For prod, serve the jars from GCS or Artifact Registry instead.
- Permissions for the cluster service account: pubsub.subscriber AND pubsub.viewer, both on the subscription only. With subscriber alone the job failed at start with PERMISSION_DENIED (run run-20261210T072921Z): subscriber has only pubsub.subscriptions.consume, and the connector also reads the subscription (pubsub.subscriptions.get, in viewer).
- schemaMode basic already returns body, messageid and publishtime (checked on the emulator). The job now carries messageid as message_id and keys dead-letter rows on it (#94).
- Live jobs use gatherMode immediate (measured in ticket M). With --once on the cluster, the source stopped by itself: "AvailableNow idle after 3 consecutive empty polls; received=1019".
- Time-box: closed. The connector is kept and the fallbacks are not needed. Still open: the restart test on the cluster (next ticket), which also forces a redelivery.
