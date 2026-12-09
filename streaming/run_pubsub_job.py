"""Command-line entry point: Pub/Sub in, valid and dead-letter Parquet out (ticket #88).

Nothing is hard-coded: project, subscription, output and checkpoint come from arguments.
--once drains the subscription and stops (Trigger.AvailableNow); without it the query runs
until stopped, one micro-batch every --interval-seconds. The connector jar is passed at submit
time with --packages (ADR-010). pyspark is imported inside main so the argument rules can be
tested without Spark installed.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass

DEFAULT_INTERVAL_SECONDS = 30
DEFAULT_DEDUPE_MINUTES = 10


@dataclass(frozen=True)
class JobConfig:
    project: str
    subscription: str
    output: str
    checkpoint: str
    interval_seconds: int | None  # None means: drain what is there, then stop
    emulator_host: str | None
    dedupe_delay_minutes: int = DEFAULT_DEDUPE_MINUTES


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pub/Sub to Parquet streaming job")
    parser.add_argument("--project", required=True, help="GCP project of the subscription")
    parser.add_argument("--subscription", required=True, help="Pub/Sub subscription name")
    parser.add_argument("--output", required=True, help="output folder or gs:// URL")
    parser.add_argument("--checkpoint", required=True, help="checkpoint folder or gs:// URL")
    parser.add_argument("--interval-seconds", type=_positive_int, default=DEFAULT_INTERVAL_SECONDS)
    parser.add_argument("--once", action="store_true", help="drain the subscription, then stop")
    parser.add_argument("--emulator-host", default=None, help="host:port of a local emulator")
    parser.add_argument(
        "--dedupe-minutes",
        type=_positive_int,
        default=DEFAULT_DEDUPE_MINUTES,
        help="drop a repeated event_id seen within this many minutes",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> JobConfig:
    args = build_parser().parse_args(argv)
    return JobConfig(
        project=args.project,
        subscription=args.subscription,
        output=args.output,
        checkpoint=args.checkpoint,
        interval_seconds=None if args.once else args.interval_seconds,
        emulator_host=args.emulator_host,
        dedupe_delay_minutes=args.dedupe_minutes,
    )


def main(argv: Sequence[str] | None = None) -> None:
    config = parse_args(argv)
    from pubsub_source import read_pubsub
    from pyspark.sql import SparkSession
    from stream_job import start_stream_query

    spark = (
        SparkSession.builder.appName("shopstream-pubsub-job")
        .config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )
    stream = read_pubsub(spark, config.project, config.subscription, config.emulator_host)
    query = start_stream_query(
        stream,
        config.output,
        config.checkpoint,
        interval_seconds=config.interval_seconds,
        watermark_delay=f"{config.dedupe_delay_minutes} minutes",
    )
    query.awaitTermination()


if __name__ == "__main__":
    main()
