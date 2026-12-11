"""The Pub/Sub streaming source (tickets #88, #94, #98, ADR-010).

read_pubsub returns a streaming DataFrame with a text column named value (the same shape the
local JSON source gives), message_id, which Pub/Sub keeps across redeliveries, and
publish_time. Measured on the local emulator (connector 1.0.1): with ackMode afterCommit a
one-shot run (--once) acks nothing, so every run rereads the backlog, and a replay lands in a
NEW micro-batch. Delivery is at-least-once, so every sink write is a MERGE on a key (#98).
Live queries use gatherMode immediate: with the connector default, a processingTime query
produced no rows in 90 s on the emulator (ticket #88; cause not verified).
Known limit: CAST(body AS STRING) replaces bytes that are not valid UTF-8, so
a binary payload would not be kept exactly in the dead-letter row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import DataFrame, SparkSession

SOURCE_FORMAT = "google-pubsub"
VALUE_COLUMN = "value"
MESSAGE_ID_COLUMN = "message_id"
PUBLISH_TIME_COLUMN = "publish_time"
# Values for the connector's gatherMode option (enum GatherMode: BATCH, IMMEDIATE).
GATHER_MODES = ("immediate", "batch")
DEFAULT_GATHER_MODE = "immediate"


def build_pubsub_options(
    project: str,
    subscription: str,
    emulator_host: str | None = None,
    gather_mode: str = DEFAULT_GATHER_MODE,
) -> dict[str, str]:
    """Connector options. emulator_host is set only for local runs against the emulator."""
    if gather_mode not in GATHER_MODES:
        raise ValueError(f"gather_mode must be one of {GATHER_MODES}, got {gather_mode!r}")
    options = {
        "projectId": project,
        "subscription": subscription,
        "ackMode": "afterCommit",
        "schemaMode": "basic",
        "gatherMode": gather_mode,
    }
    if emulator_host:
        options["emulatorHost"] = emulator_host
    return options


def read_pubsub(
    spark: SparkSession,
    project: str,
    subscription: str,
    emulator_host: str | None = None,
    gather_mode: str = DEFAULT_GATHER_MODE,
) -> DataFrame:
    stream = (
        spark.readStream.format(SOURCE_FORMAT)
        .options(**build_pubsub_options(project, subscription, emulator_host, gather_mode))
        .load()
    )
    return stream.selectExpr(
        f"CAST(body AS STRING) AS {VALUE_COLUMN}",
        f"messageid AS {MESSAGE_ID_COLUMN}",
        f"publishtime AS {PUBLISH_TIME_COLUMN}",
    )
