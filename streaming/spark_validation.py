"""Run the pure validator inside Spark (guide 9.1 stage 2, ticket #77).

The rules live in event_validation.py. This file only wraps them: it takes a DataFrame of
raw message text and returns two DataFrames, valid events and dead-letter rows. It works on
a batch DataFrame and on a streaming one, so the streaming job can call it from
foreachBatch. ingestion_time is passed in, so a micro-batch gets one stamp and a test gets
a fixed one. Nothing here reads a clock.
"""

from collections.abc import Callable
from datetime import datetime

from event_validation import DeadLetter, validate_message
from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import (
    BooleanType,
    IntegerType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

# price stays a string in this stage on purpose: exact money typing is a Silver decision.
_EVENT_FIELDS = [
    StructField("event_id", StringType()),
    StructField("event_type", StringType()),
    StructField("event_time", TimestampType()),
    StructField("user_id", StringType()),
    StructField("session_id", StringType()),
    StructField("product_id", StringType()),
    StructField("price", StringType()),
    StructField("device", StringType()),
    StructField("country", StringType()),
    StructField("schema_version", IntegerType()),
]
VALID_COLUMNS: tuple[str, ...] = tuple(field.name for field in _EVENT_FIELDS)
CLASSIFIED_SCHEMA = StructType(
    [StructField("is_valid", BooleanType(), False), StructField("error_reason", StringType())]
    + _EVENT_FIELDS
)


def make_classifier(ingestion_time: datetime) -> Callable[[str | None], tuple[object, ...]]:
    """Build the function Spark runs on each raw message. A null message becomes empty text."""

    def classify(raw: str | None) -> tuple[object, ...]:
        text = raw if isinstance(raw, str) else ""
        result = validate_message(text, ingestion_time)
        if isinstance(result, DeadLetter):
            return (False, result.error_reason, *([None] * len(_EVENT_FIELDS)))
        return (
            True,
            None,
            result.event_id,
            result.event_type,
            result.event_time,
            result.user_id,
            result.session_id,
            result.product_id,
            str(result.price),
            result.device,
            result.country,
            result.schema_version,
        )

    return classify


def split_messages(
    messages: DataFrame,
    raw_column: str,
    ingestion_time: datetime,
    id_column: str | None = None,
) -> tuple[DataFrame, DataFrame]:
    """Return (valid_events, dead_letters). Every input row lands in exactly one of them.

    id_column, when given (Pub/Sub message_id), is carried into both outputs as message_id.
    """
    if ingestion_time.tzinfo is None:
        raise ValueError("ingestion_time must be timezone-aware (use UTC)")
    classify = F.udf(make_classifier(ingestion_time), CLASSIFIED_SCHEMA)
    classified = messages.withColumn("_result", classify(F.col(raw_column)))
    extra = [] if id_column is None else [F.col(id_column).alias("message_id")]
    valid = classified.where(F.col("_result.is_valid")).select(
        *[F.col(f"_result.{name}") for name in VALID_COLUMNS], *extra
    )
    dead = classified.where(~F.col("_result.is_valid")).select(
        F.col(raw_column).alias("raw_payload"),
        F.col("_result.error_reason").alias("error_reason"),
        F.lit(ingestion_time).alias("ingestion_time"),
        *extra,
    )
    return valid, dead
