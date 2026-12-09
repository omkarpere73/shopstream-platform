# ADR 011: Streaming dedupe on event_id

## Context
Pub/Sub delivers at-least-once. Measured on the local emulator (connector 1.0.1, 9 Dec 2026):
a one-shot run with ackMode afterCommit acks nothing, and the replayed messages arrive in a NEW
micro-batch with a new batch_id (15 rows, 10 distinct event_id after two runs). The per-batch_id
overwrite in the batch writer only protects against Spark retrying the same batch.

## Options considered
1. dropDuplicatesWithinWatermark in the stream, watermark on event time (the guide's wording).
2. The same operator, watermark on arrival time.
3. Only a MERGE on event_id in the sink (Iceberg, ticket 3).

## Decision
Option 2 now, option 3 as the final guarantee. Event-time watermarks drop data older than the
watermark, which would silently lose the 12 to 20 minute late events and break ADR-008.
Arrival time never drops for lateness. Only valid events are deduplicated; invalid messages get
a unique key so no dead-letter row is collapsed. Default window: 10 minutes (--dedupe-minutes).

## Consequences
- A duplicate arriving more than the window after the first copy (for example a replay after a
  restart) passes this step. The Iceberg MERGE on event_id must remove it.
- State holds one key per valid event for the window: state size is a metric to record on the
  cluster.
- A deliberate difference from the guide (event-time watermark). Event-time watermarks come back
  only if windowed aggregates are built in streaming.
- Not verified: behaviour of dropDuplicatesWithinWatermark against the Apache Spark 4.1 docs. It
  is exercised by the Spark tests in this repo (PySpark 4.1.2).
