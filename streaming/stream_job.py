"""A Structured Streaming query: raw messages in, Iceberg Bronze, Silver and dead letter out.

Tickets #83, #88, #94, #98. Each micro-batch lands every distinct message in Bronze (raw), then
split_messages (the pure rules) sends valid events to Silver and the rest to the dead-letter
table. All three writes are insert-only MERGEs (iceberg_sink.py), so if Spark runs the same
batch again after a failure, or Pub/Sub redelivers a message, no row is added twice. Progress
is tracked in a checkpoint folder that belongs to this query only. The input is any streaming
DataFrame with a text column value and an id column message_id: Pub/Sub (run_pubsub_job.py)
or a folder of JSON lines (start_query, used by the local tests). The stream dedupe of #90 is
optional (watermark_delay); the MERGE on event_id is what guarantees no duplicates (ADR-011).
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from dedupe import dedupe_stream
from iceberg_sink import LakeTables, create_tables, merge_new_rows
from locations import Location
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.streaming import StreamingQuery
from spark_validation import split_messages

RAW_COLUMN = "value"  # the message text, as every source names it
ID_COLUMN = "message_id"  # transport id; Pub/Sub keeps it across redeliveries
PUBLISH_COLUMN = "publish_time"  # only the Pub/Sub source has it
JSON_INPUT_SCHEMA = f"{RAW_COLUMN} string, {ID_COLUMN} string"
Clock = Callable[[], datetime]
BatchWriter = Callable[[DataFrame, int], None]


def utc_now() -> datetime:
    return datetime.now(UTC)


def bronze_rows(batch: DataFrame, ingestion_time: datetime, batch_id: int) -> DataFrame:
    """Every message as received, plus when and in which micro-batch it landed."""
    if PUBLISH_COLUMN in batch.columns:
        publish = F.col(PUBLISH_COLUMN)
    else:
        publish = F.lit(None).cast("timestamp")
    return batch.select(
        F.col(ID_COLUMN).alias("message_id"),
        F.col(RAW_COLUMN).alias("raw_payload"),
        publish.alias("publish_time"),
        F.lit(ingestion_time).alias("ingestion_time"),
        F.lit(batch_id).cast("bigint").alias("batch_id"),
    )


def make_batch_writer(tables: LakeTables, clock: Clock = utc_now) -> BatchWriter:
    """Build the function foreachBatch calls. Running it twice for one batch adds no rows."""

    def write_batch(batch: DataFrame, batch_id: int) -> None:
        # Cache the batch: it feeds three writes, and with stream dedupe it comes out of a
        # stateful operator that must not run twice for one micro-batch.
        started = time.monotonic()
        batch.persist()
        try:
            partitions = batch.rdd.getNumPartitions()
            rows = batch.count()
            stamp = clock()
            merge_new_rows(
                bronze_rows(batch, stamp, batch_id), tables.bronze, "message_id", "bronze_src"
            )
            valid, dead = split_messages(batch, RAW_COLUMN, stamp, ID_COLUMN)
            merge_new_rows(valid, tables.silver, "event_id", "silver_src")
            merge_new_rows(dead, tables.dead_letter, "message_id", "dead_letter_src")
            bronze_total = batch.sparkSession.table(tables.bronze).count()
        finally:
            batch.unpersist()
        # One line per batch in the driver output; the session script shows these live.
        seconds = time.monotonic() - started
        print(
            f"BATCH_STATS batch_id={batch_id} partitions={partitions}"
            f" seconds={seconds:.1f} rows={rows} bronze_total={bronze_total}",
            flush=True,
        )

    return write_batch


def start_stream_query(
    stream_df: DataFrame,
    checkpoint: Location,
    tables: LakeTables,
    clock: Clock = utc_now,
    interval_seconds: int | None = None,
    watermark_delay: str | None = None,
) -> StreamingQuery:
    """Create the tables if needed, then start the query.

    interval_seconds None means: process what is there, then stop. watermark_delay, for
    example "10 minutes", adds the optional stream dedupe on event_id (dedupe.py); without it
    the MERGE on event_id alone removes duplicates.
    """
    create_tables(stream_df.sparkSession, tables)
    if watermark_delay is not None:
        stream_df = dedupe_stream(stream_df, RAW_COLUMN, watermark_delay, ID_COLUMN)
    writer = stream_df.writeStream.foreachBatch(make_batch_writer(tables, clock)).option(
        "checkpointLocation", str(checkpoint)
    )
    if interval_seconds is None:
        writer = writer.trigger(availableNow=True)
    else:
        writer = writer.trigger(processingTime=f"{interval_seconds} seconds")
    return writer.start()


def start_query(
    spark: SparkSession,
    input_dir: Path,
    checkpoint_dir: Path,
    tables: LakeTables,
    clock: Clock = utc_now,
    interval_seconds: int | None = None,
) -> StreamingQuery:
    """Local source for tests: a folder of JSON lines, each with value and message_id."""
    stream = spark.readStream.schema(JSON_INPUT_SCHEMA).json(str(input_dir))
    return start_stream_query(stream, checkpoint_dir, tables, clock, interval_seconds)
