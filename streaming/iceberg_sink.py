"""Iceberg sinks: Bronze, Silver and dead-letter tables with insert-only MERGE (ticket #98).

One Hadoop catalog per bucket (bronze, silver, deadletter). A Hadoop catalog is only safe with
one writer per table at a time (Iceberg docs; ADR-002 amendment), so only the streaming job
writes while it runs. Every write is MERGE ... WHEN NOT MATCHED THEN INSERT on a key that
survives a batch retry and a Pub/Sub redelivery: message_id for Bronze and dead letter,
event_id for Silver. Replaying a batch or a message therefore adds no rows. An empty input is
skipped, because a MERGE that inserts nothing still commits a snapshot (smoke test, #98).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import DataFrame, SparkSession

ICEBERG_VERSION = "1.11.0"  # the same version as the Dataproc 3.0 optional component
ICEBERG_PACKAGE = f"org.apache.iceberg:iceberg-spark-runtime-4.1_2.13:{ICEBERG_VERSION}"
ICEBERG_EXTENSIONS = "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions"
CATALOGS = ("bronze", "silver", "deadletter")
DEFAULT_NAMESPACE = "clickstream"

BRONZE_COLUMNS = (
    "message_id string, raw_payload string, publish_time timestamp, "
    "ingestion_time timestamp, batch_id bigint"
)
SILVER_COLUMNS = (
    "event_id string, event_type string, event_time timestamp, user_id string, "
    "session_id string, product_id string, price string, device string, country string, "
    "schema_version int, message_id string"
)
DEAD_LETTER_COLUMNS = (
    "raw_payload string, error_reason string, ingestion_time timestamp, message_id string"
)


@dataclass(frozen=True)
class LakeTables:
    bronze: str
    silver: str
    dead_letter: str

    @classmethod
    def in_namespace(cls, namespace: str) -> LakeTables:
        return cls(
            bronze=f"bronze.{namespace}.events_raw",
            silver=f"silver.{namespace}.events",
            dead_letter=f"deadletter.{namespace}.events_invalid",
        )


def column_names(columns: str) -> list[str]:
    """Names from a column list such as 'a string, b int'."""
    return [part.split()[0] for part in columns.split(",")]


def catalog_conf(warehouses: dict[str, str]) -> dict[str, str]:
    """Spark settings: the Iceberg SQL extensions and one Hadoop catalog per layer."""
    missing = sorted(set(CATALOGS) - set(warehouses))
    if missing:
        raise ValueError(f"no warehouse for catalogs: {missing}")
    conf = {"spark.sql.extensions": ICEBERG_EXTENSIONS}
    for name in CATALOGS:
        prefix = f"spark.sql.catalog.{name}"
        conf[prefix] = "org.apache.iceberg.spark.SparkCatalog"
        conf[f"{prefix}.type"] = "hadoop"
        conf[f"{prefix}.warehouse"] = warehouses[name]
        # A streaming query writes from a cloned session with its own catalog; with the
        # default table cache, another session kept reading a stale snapshot (#98 tests).
        conf[f"{prefix}.cache-enabled"] = "false"
    return conf


def create_table_statements(tables: LakeTables) -> list[str]:
    """CREATE NAMESPACE and CREATE TABLE statements, all IF NOT EXISTS (safe on every start)."""
    specs = (
        (tables.bronze, BRONZE_COLUMNS, "days(ingestion_time)"),
        (tables.silver, SILVER_COLUMNS, "days(event_time)"),
        (tables.dead_letter, DEAD_LETTER_COLUMNS, "days(ingestion_time)"),
    )
    statements: list[str] = []
    for table, columns, partition in specs:
        statements.append(f"CREATE NAMESPACE IF NOT EXISTS {table.rsplit('.', 1)[0]}")
        statements.append(
            f"CREATE TABLE IF NOT EXISTS {table} ({columns}) USING iceberg "
            f"PARTITIONED BY ({partition})"
        )
    return statements


def merge_sql(table: str, view: str, key: str) -> str:
    """Insert-only MERGE: a row whose key is already in the table is ignored."""
    return (
        f"MERGE INTO {table} t USING {view} s ON t.{key} = s.{key} "
        "WHEN NOT MATCHED THEN INSERT *"
    )


def add_lake_arguments(parser: argparse.ArgumentParser) -> None:
    """--bronze-warehouse, --silver-warehouse, --deadletter-warehouse and --namespace."""
    for name in CATALOGS:
        parser.add_argument(
            f"--{name}-warehouse", required=True, help=f"{name} catalog, e.g. gs://BUCKET/lake"
        )
    parser.add_argument("--namespace", default=DEFAULT_NAMESPACE, help="Iceberg namespace")


def lake_warehouses(args: argparse.Namespace) -> dict[str, str]:
    return {name: getattr(args, f"{name}_warehouse") for name in CATALOGS}


def create_tables(spark: SparkSession, tables: LakeTables) -> None:
    for statement in create_table_statements(tables):
        spark.sql(statement)


def merge_new_rows(frame: DataFrame, table: str, key: str, view: str) -> None:
    """Insert rows whose key is not in the table yet; repeats inside frame are dropped first.

    Skipped when frame is empty, so an empty micro-batch commits no snapshot.
    """
    if frame.isEmpty():
        return
    frame.dropDuplicates([key]).createOrReplaceTempView(view)
    frame.sparkSession.sql(merge_sql(table, view, key))
