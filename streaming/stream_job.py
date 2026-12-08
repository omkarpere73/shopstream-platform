"""A Structured Streaming query: raw lines in, valid and dead-letter rows out (ticket #83).

Each micro-batch is split by split_messages (the pure rules, ticket #73 and #77) and written
as Parquet. Output folders are keyed by batch_id and overwritten, so if Spark runs the same
batch again after a failure the result is the same, not doubled. Progress is tracked in a
checkpoint folder that belongs to this query only. The source here is a folder of text files
standing in for Pub/Sub (ADR-010); only start_query changes when the real source arrives.
This file does not remove duplicate events: that is the next step.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.streaming import StreamingQuery
from spark_validation import split_messages

RAW_COLUMN = "value"  # the column the text source puts each line in
Clock = Callable[[], datetime]
BatchWriter = Callable[[DataFrame, int], None]


def utc_now() -> datetime:
    return datetime.now(UTC)


def make_batch_writer(output_dir: Path, clock: Clock = utc_now) -> BatchWriter:
    """Build the function foreachBatch calls. Same batch_id again means same folders again."""

    def write_batch(batch: DataFrame, batch_id: int) -> None:
        valid, dead = split_messages(batch, RAW_COLUMN, clock())
        valid.write.mode("overwrite").parquet(str(output_dir / "valid" / f"batch_id={batch_id}"))
        dead.write.mode("overwrite").parquet(
            str(output_dir / "dead_letter" / f"batch_id={batch_id}")
        )

    return write_batch


def start_query(
    spark: SparkSession,
    input_dir: Path,
    output_dir: Path,
    checkpoint_dir: Path,
    clock: Clock = utc_now,
    interval_seconds: int | None = None,
) -> StreamingQuery:
    """Start the query. interval_seconds None means: process what is there, then stop."""
    stream = spark.readStream.format("text").load(str(input_dir))
    writer = stream.writeStream.foreachBatch(make_batch_writer(output_dir, clock)).option(
        "checkpointLocation", str(checkpoint_dir)
    )
    if interval_seconds is None:
        writer = writer.trigger(availableNow=True)
    else:
        writer = writer.trigger(processingTime=f"{interval_seconds} seconds")
    return writer.start()
