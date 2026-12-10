"""A Structured Streaming query: raw lines in, valid and dead-letter rows out (tickets #83, #88).

Each micro-batch is split by split_messages (the pure rules, ticket #73 and #77) and written
as Parquet. Output folders are keyed by batch_id and overwritten, so if Spark runs the same
batch again after a failure the result is the same, not doubled. Progress is tracked in a
checkpoint folder that belongs to this query only. start_stream_query takes any streaming
DataFrame with a text column named value: a folder of text files (start_query, used by the
local tests) or Pub/Sub (run_pubsub_job.py, ADR-010). Locations may be local paths or gs://
URLs. Duplicates are removed by dedupe.py when watermark_delay is set (ADR-011).
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from dedupe import dedupe_stream
from locations import Location, join_location
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.streaming import StreamingQuery
from spark_validation import split_messages

RAW_COLUMN = "value"  # the column every source puts each message in
Clock = Callable[[], datetime]
BatchWriter = Callable[[DataFrame, int], None]


def utc_now() -> datetime:
    return datetime.now(UTC)


def make_batch_writer(
    output: Location, clock: Clock = utc_now, id_column: str | None = None
) -> BatchWriter:
    """Build the function foreachBatch calls. Same batch_id again means same folders again."""

    def write_batch(batch: DataFrame, batch_id: int) -> None:
        # Cache the batch: it is read by two writes, and with dedupe it comes out of a stateful
        # operator that must not run twice for one micro-batch.
        started = time.monotonic()
        batch.persist()
        try:
            partitions = batch.rdd.getNumPartitions()
            valid, dead = split_messages(batch, RAW_COLUMN, clock(), id_column)
            valid.write.mode("overwrite").parquet(
                join_location(output, "valid", f"batch_id={batch_id}")
            )
            dead.write.mode("overwrite").parquet(
                join_location(output, "dead_letter", f"batch_id={batch_id}")
            )
        finally:
            batch.unpersist()
        # One line per batch in the driver output; the session script shows these live.
        seconds = time.monotonic() - started
        print(
            f"BATCH_STATS batch_id={batch_id} partitions={partitions} seconds={seconds:.1f}",
            flush=True,
        )

    return write_batch


def start_stream_query(
    stream_df: DataFrame,
    output: Location,
    checkpoint: Location,
    clock: Clock = utc_now,
    interval_seconds: int | None = None,
    watermark_delay: str | None = None,
    message_id_column: str | None = None,
) -> StreamingQuery:
    """Start the query. interval_seconds None means: process what is there, then stop.

    watermark_delay, for example "10 minutes", turns on dedupe on event_id (dedupe.py).
    None leaves duplicates in, as the first local tests expect. message_id_column names a
    transport id (Pub/Sub) that keys dead-letter rows, so a redelivery lands once (#94).
    """
    if watermark_delay is not None:
        stream_df = dedupe_stream(stream_df, RAW_COLUMN, watermark_delay, message_id_column)
    writer = stream_df.writeStream.foreachBatch(
        make_batch_writer(output, clock, message_id_column)
    ).option("checkpointLocation", str(checkpoint))
    if interval_seconds is None:
        writer = writer.trigger(availableNow=True)
    else:
        writer = writer.trigger(processingTime=f"{interval_seconds} seconds")
    return writer.start()


def start_query(
    spark: SparkSession,
    input_dir: Path,
    output_dir: Path,
    checkpoint_dir: Path,
    clock: Clock = utc_now,
    interval_seconds: int | None = None,
    watermark_delay: str | None = None,
) -> StreamingQuery:
    """Local file source: a folder of text files stands in for Pub/Sub."""
    stream = spark.readStream.format("text").load(str(input_dir))
    return start_stream_query(
        stream, output_dir, checkpoint_dir, clock, interval_seconds, watermark_delay
    )
