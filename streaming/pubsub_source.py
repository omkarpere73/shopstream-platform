"""The Pub/Sub streaming source (ticket #88, ADR-010).

read_pubsub returns a streaming DataFrame with one text column named value, the same shape
the local text source gives, so the rest of the job does not care where lines come from.
ackMode afterCommit means a message is acknowledged only after the micro-batch that read it
finished, so a crash replays messages instead of losing them (at-least-once: dedupe is the
next ticket). Known limit: CAST(body AS STRING) replaces bytes that are not valid UTF-8, so
a binary payload would not be kept exactly in the dead-letter row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import DataFrame, SparkSession

SOURCE_FORMAT = "google-pubsub"
VALUE_COLUMN = "value"


def build_pubsub_options(
    project: str, subscription: str, emulator_host: str | None = None
) -> dict[str, str]:
    """Connector options. emulator_host is set only for local runs against the emulator."""
    options = {
        "projectId": project,
        "subscription": subscription,
        "ackMode": "afterCommit",
        "schemaMode": "basic",
    }
    if emulator_host:
        options["emulatorHost"] = emulator_host
    return options


def read_pubsub(
    spark: SparkSession, project: str, subscription: str, emulator_host: str | None = None
) -> DataFrame:
    stream = (
        spark.readStream.format(SOURCE_FORMAT)
        .options(**build_pubsub_options(project, subscription, emulator_host))
        .load()
    )
    return stream.selectExpr(f"CAST(body AS STRING) AS {VALUE_COLUMN}")
