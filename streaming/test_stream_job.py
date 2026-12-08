"""Streaming job tests (ticket #83). They need Spark; in the main .venv they are skipped."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


def fixed_clock() -> datetime:
    return NOW


def write_input(folder: Path, name: str, texts: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("".join(f"{text}\n" for text in texts), encoding="utf-8")


def split_sends(sends: list[tuple[str, str]]) -> tuple[list[str], list[str]]:
    """(texts that should be valid, texts that are malformed), using the simulator's own labels."""
    good = [text for kind, text in sends if kind != "malformed"]
    bad = [text for kind, text in sends if kind == "malformed"]
    return good, bad


def row_counts(spark: SparkSession, output: Path) -> tuple[int, int]:
    valid = spark.read.parquet(str(output / "valid")).count()
    dead = spark.read.parquet(str(output / "dead_letter")).count()
    return valid, dead


def run_to_completion(spark: SparkSession, input_dir: Path, output: Path, checkpoint: Path) -> None:
    from stream_job import start_query

    query = start_query(spark, input_dir, output, checkpoint, clock=fixed_clock)
    assert query.awaitTermination(180)


def test_restart_resumes_from_checkpoint_without_loss_or_duplicates(
    spark: SparkSession, sends: list[tuple[str, str]], tmp_path: Path
) -> None:
    good, bad = split_sends(sends)
    assert len(bad) >= 2
    half_good, half_bad = len(good) // 2, len(bad) // 2
    input_dir, output, checkpoint = tmp_path / "in", tmp_path / "out", tmp_path / "ckpt"

    write_input(input_dir, "part-1.jsonl", good[:half_good] + bad[:half_bad])
    run_to_completion(spark, input_dir, output, checkpoint)
    assert row_counts(spark, output) == (half_good, half_bad)

    write_input(input_dir, "part-2.jsonl", good[half_good:] + bad[half_bad:])
    run_to_completion(spark, input_dir, output, checkpoint)
    # Totals equal the input. If the restart re-read part 1, these would be too high.
    assert row_counts(spark, output) == (len(good), len(bad))
    payloads = spark.read.parquet(str(output / "dead_letter")).select("raw_payload").collect()
    assert sorted(row.raw_payload for row in payloads) == sorted(bad)


def test_same_batch_id_twice_does_not_duplicate(
    spark: SparkSession, sends: list[tuple[str, str]], tmp_path: Path
) -> None:
    from stream_job import make_batch_writer

    good, bad = split_sends(sends)
    texts = good[:40] + bad[:2]
    frame = spark.createDataFrame([(text,) for text in texts], "value string")
    write_batch = make_batch_writer(tmp_path, fixed_clock)
    write_batch(frame, 7)
    write_batch(frame, 7)
    assert row_counts(spark, tmp_path) == (40, 2)
