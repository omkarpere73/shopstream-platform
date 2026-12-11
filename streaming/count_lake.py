"""Print row counts of the three lake tables (ticket #98).

Submitted to the cluster after a session: the tables live in gs://, and only the cluster has
the GCS connector and Iceberg. Prints one LAKE_COUNTS line that the session script checks.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from iceberg_sink import LakeTables, add_lake_arguments, catalog_conf, lake_warehouses


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Count rows in the lake tables")
    add_lake_arguments(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    from pyspark.sql import SparkSession

    spark = (
        SparkSession.builder.appName("shopstream-count-lake")
        .config(map=catalog_conf(lake_warehouses(args)))
        .getOrCreate()
    )
    tables = LakeTables.in_namespace(args.namespace)
    bronze = spark.table(tables.bronze)
    silver = spark.table(tables.silver)
    dead = spark.table(tables.dead_letter)
    parts = [
        f"bronze={bronze.count()}",
        f"bronze_distinct_message_id={bronze.select('message_id').distinct().count()}",
        f"silver={silver.count()}",
        f"silver_distinct_event_id={silver.select('event_id').distinct().count()}",
        f"dead_letter={dead.count()}",
        f"dead_letter_distinct_message_id={dead.select('message_id').distinct().count()}",
    ]
    for name in (tables.bronze, tables.silver, tables.dead_letter):
        snapshots = spark.sql(f"SELECT count(*) AS n FROM {name}.snapshots").first().n
        parts.append(f"snapshots[{name.split('.')[0]}]={snapshots}")
    print("LAKE_COUNTS " + " ".join(parts), flush=True)
    spark.stop()


if __name__ == "__main__":
    main()
