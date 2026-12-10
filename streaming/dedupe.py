"""Streaming dedupe on event_id (guide 9.1 stage 4, ticket #90, ADR-011).

Pub/Sub is at-least-once, so the same event can arrive in different micro-batches (measured
on the emulator). foreachBatch sees one batch only, so those repeats are invisible there.
This module keeps the keys seen so far as Spark state, upstream of foreachBatch, and
dropDuplicatesWithinWatermark drops a repeat while its key is still in state.

The watermark runs on ARRIVAL time (when Spark first saw the row), not on event time. On
purpose: a late event is never dropped as too late, it is kept. The cost: a duplicate that
arrives more than the delay after the first copy passes as new, so the Iceberg MERGE on
event_id stays the final guarantee.

Valid events are deduplicated on event_id. A message that fails validation is keyed on its
transport message_id when the source has one (Pub/Sub keeps it across redeliveries, ticket
#94), else on a unique key, so distinct dead-letter messages are never collapsed (ADR-008).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from event_validation import ValidEvent, validate_message

if TYPE_CHECKING:
    from pyspark.sql import DataFrame

KEY_COLUMN = "_dedupe_key"
ARRIVAL_COLUMN = "_arrival_time"
# validate_message needs a timezone-aware stamp; valid events do not use it.
_UNUSED_STAMP = datetime(1970, 1, 1, tzinfo=UTC)


def extract_event_id(raw: str | None) -> str | None:
    """event_id of a valid event, else None (invalid, malformed or null message)."""
    result = validate_message(raw if isinstance(raw, str) else "", _UNUSED_STAMP)
    return result.event_id if isinstance(result, ValidEvent) else None


def dedupe_stream(
    stream_df: DataFrame, raw_column: str, delay: str, id_column: str | None = None
) -> DataFrame:
    """Return the stream without repeats. Keeps raw_column, and id_column when given."""
    from pyspark.sql import functions as F
    from pyspark.sql.types import StringType

    extract = F.udf(lambda raw: extract_event_id(raw), StringType())
    keep = [raw_column] if id_column is None else [raw_column, id_column]
    fallbacks = [F.expr("concat('raw:', uuid())")]
    if id_column is not None:
        # A null message_id makes concat null, so the unique key still applies.
        fallbacks.insert(0, F.concat(F.lit("msg:"), F.col(id_column)))
    keyed = stream_df.select(
        *[F.col(name) for name in keep],
        F.coalesce(extract(F.col(raw_column)), *fallbacks).alias(KEY_COLUMN),
        F.current_timestamp().alias(ARRIVAL_COLUMN),
    )
    return (
        keyed.withWatermark(ARRIVAL_COLUMN, delay)
        .dropDuplicatesWithinWatermark([KEY_COLUMN])
        .select(*keep)
    )
