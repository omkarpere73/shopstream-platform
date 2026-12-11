"""Command-line entry point: Pub/Sub in, Iceberg Bronze, Silver and dead letter out.

Tickets #88, #94, #98. Nothing is hard-coded: project, subscription, warehouses and checkpoint
come from arguments. --once drains the subscription and stops (Trigger.AvailableNow); without
it the query runs until stopped, one micro-batch every --interval-seconds. The connector jar
is passed at submit time (ADR-010); Iceberg comes from the Dataproc optional component, or
from --packages locally. pyspark is imported inside main, so the argument rules are tested
without it.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass

from iceberg_sink import LakeTables, add_lake_arguments, catalog_conf, lake_warehouses

DEFAULT_INTERVAL_SECONDS = 30
DEFAULT_SHUFFLE_PARTITIONS = 4


@dataclass(frozen=True)
class JobConfig:
    project: str
    subscription: str
    warehouses: dict[str, str]
    namespace: str
    checkpoint: str
    interval_seconds: int | None  # None means: drain what is there, then stop
    emulator_host: str | None
    dedupe_delay_minutes: int | None = None  # None: no stream dedupe; MERGE is the guarantee
    shuffle_partitions: int = DEFAULT_SHUFFLE_PARTITIONS


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pub/Sub to Iceberg streaming job")
    parser.add_argument("--project", required=True, help="GCP project of the subscription")
    parser.add_argument("--subscription", required=True, help="Pub/Sub subscription name")
    add_lake_arguments(parser)
    parser.add_argument("--checkpoint", required=True, help="checkpoint folder or gs:// URL")
    parser.add_argument("--interval-seconds", type=_positive_int, default=DEFAULT_INTERVAL_SECONDS)
    parser.add_argument("--once", action="store_true", help="drain the subscription, then stop")
    parser.add_argument("--emulator-host", default=None, help="host:port of a local emulator")
    parser.add_argument(
        "--dedupe-minutes",
        type=_positive_int,
        default=None,
        help="optional stream dedupe on event_id within this many minutes (off by default)",
    )
    parser.add_argument(
        "--shuffle-partitions",
        type=_positive_int,
        default=DEFAULT_SHUFFLE_PARTITIONS,
        help="spark.sql.shuffle.partitions; fixed in the checkpoint on its first run",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> JobConfig:
    args = build_parser().parse_args(argv)
    return JobConfig(
        project=args.project,
        subscription=args.subscription,
        warehouses=lake_warehouses(args),
        namespace=args.namespace,
        checkpoint=args.checkpoint,
        interval_seconds=None if args.once else args.interval_seconds,
        emulator_host=args.emulator_host,
        dedupe_delay_minutes=args.dedupe_minutes,
        shuffle_partitions=args.shuffle_partitions,
    )


def main(argv: Sequence[str] | None = None) -> None:
    config = parse_args(argv)
    from pubsub_source import read_pubsub
    from pyspark.sql import SparkSession
    from stream_job import start_stream_query

    spark = (
        SparkSession.builder.appName("shopstream-pubsub-job")
        .config("spark.sql.session.timeZone", "UTC")
        .config(map=catalog_conf(config.warehouses))
        .getOrCreate()
    )
    # Set before the query starts: the checkpoint fixes the state partitions on its first run.
    cluster_default = spark.conf.get("spark.sql.shuffle.partitions")
    spark.conf.set("spark.sql.shuffle.partitions", str(config.shuffle_partitions))
    print(
        f"JOB_CONFIG shuffle_partitions cluster_default={cluster_default}"
        f" in_use={config.shuffle_partitions} namespace={config.namespace}",
        flush=True,
    )
    stream = read_pubsub(spark, config.project, config.subscription, config.emulator_host)
    delay = None
    if config.dedupe_delay_minutes is not None:
        delay = f"{config.dedupe_delay_minutes} minutes"
    query = start_stream_query(
        stream,
        config.checkpoint,
        LakeTables.in_namespace(config.namespace),
        interval_seconds=config.interval_seconds,
        watermark_delay=delay,
    )
    query.awaitTermination()


if __name__ == "__main__":
    main()
