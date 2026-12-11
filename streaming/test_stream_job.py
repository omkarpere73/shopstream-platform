"""Streaming job tests (#83, #98). They need Spark and Iceberg; the main .venv skips them."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from iceberg_sink import LakeTables

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


def fixed_clock() -> datetime:
    return NOW


@pytest.fixture
def tables() -> LakeTables:
    """A fresh namespace per test, so tests never see each other's rows."""
    return LakeTables.in_namespace(f"t{uuid.uuid4().hex[:12]}")


def write_input(folder: Path, name: str, rows: list[tuple[str, str]]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"value": text, "message_id": mid}) for text, mid in rows]
    (folder / name).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def with_ids(texts: list[str], prefix: str) -> list[tuple[str, str]]:
    """Give each text its own message id, as Pub/Sub does for every publish."""
    return [(text, f"{prefix}{number}") for number, text in enumerate(texts)]


def distinct_events(texts: list[str]) -> int:
    return len({json.loads(text)["event_id"] for text in texts})


def counts(spark: SparkSession, tables: LakeTables) -> tuple[int, int, int]:
    return (
        spark.table(tables.bronze).count(),
        spark.table(tables.silver).count(),
        spark.table(tables.dead_letter).count(),
    )


def run_to_completion(
    spark: SparkSession, input_dir: Path, checkpoint: Path, tables: LakeTables
) -> None:
    from stream_job import start_query

    query = start_query(spark, input_dir, checkpoint, tables, clock=fixed_clock)
    assert query.awaitTermination(180)


def test_restart_resumes_without_loss_or_duplicates(
    spark: SparkSession, sends: list[tuple[str, str]], tables: LakeTables, tmp_path: Path
) -> None:
    rows = with_ids([text for _, text in sends], "m")
    good = [text for kind, text in sends if kind != "malformed"]
    bad = [text for kind, text in sends if kind == "malformed"]
    half = len(rows) // 2
    input_dir, checkpoint = tmp_path / "in", tmp_path / "ckpt"

    write_input(input_dir, "part-1.jsonl", rows[:half])
    run_to_completion(spark, input_dir, checkpoint, tables)
    assert spark.table(tables.bronze).count() == half

    write_input(input_dir, "part-2.jsonl", rows[half:])
    run_to_completion(spark, input_dir, checkpoint, tables)
    # If the restart re-read part 1, Bronze would hold more rows than were sent.
    assert counts(spark, tables) == (len(rows), distinct_events(good), len(bad))


def test_same_batch_twice_adds_no_rows(
    spark: SparkSession, sends: list[tuple[str, str]], tables: LakeTables
) -> None:
    from iceberg_sink import create_tables
    from stream_job import make_batch_writer

    good = [text for kind, text in sends if kind == "valid"][:40]
    bad = [text for kind, text in sends if kind == "malformed"][:2]
    frame = spark.createDataFrame(with_ids(good + bad, "m"), "value string, message_id string")
    create_tables(spark, tables)
    write_batch = make_batch_writer(tables, fixed_clock)
    write_batch(frame, 7)
    write_batch(frame, 7)
    assert counts(spark, tables) == (42, distinct_events(good), 2)


def test_redelivered_messages_add_no_rows(
    spark: SparkSession, sends: list[tuple[str, str]], tables: LakeTables, tmp_path: Path
) -> None:
    rows = with_ids([text for _, text in sends][:30], "m")
    good = [text for kind, text in sends[:30] if kind != "malformed"]
    bad = [text for kind, text in sends[:30] if kind == "malformed"]
    input_dir, checkpoint = tmp_path / "in", tmp_path / "ckpt"

    write_input(input_dir, "part-1.jsonl", rows)
    run_to_completion(spark, input_dir, checkpoint, tables)
    first = counts(spark, tables)
    assert first == (30, distinct_events(good), len(bad))  # rows really landed
    write_input(input_dir, "part-2.jsonl", rows)  # same message ids: a redelivery
    run_to_completion(spark, input_dir, checkpoint, tables)
    assert counts(spark, tables) == first


def test_a_republished_event_is_twice_in_bronze_once_in_silver(
    spark: SparkSession, sends: list[tuple[str, str]], tables: LakeTables, tmp_path: Path
) -> None:
    text = next(text for kind, text in sends if kind == "valid")
    input_dir, checkpoint = tmp_path / "in", tmp_path / "ckpt"

    write_input(input_dir, "part-1.jsonl", [(text, "m1"), (text, "m2")])
    run_to_completion(spark, input_dir, checkpoint, tables)
    assert counts(spark, tables) == (2, 1, 0)


def test_empty_batch_commits_no_snapshot(spark: SparkSession, tables: LakeTables) -> None:
    from iceberg_sink import create_tables
    from stream_job import make_batch_writer

    create_tables(spark, tables)
    empty = spark.createDataFrame([], "value string, message_id string")
    make_batch_writer(tables, fixed_clock)(empty, 0)
    for name in (tables.bronze, tables.silver, tables.dead_letter):
        assert spark.sql(f"SELECT count(*) AS n FROM {name}.snapshots").first().n == 0
