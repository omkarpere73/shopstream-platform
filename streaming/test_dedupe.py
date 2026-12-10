"""Dedupe tests (ticket #90). The pure ones run anywhere; the Spark ones need Spark."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from dedupe import extract_event_id

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
EVENT_ID = "3f2b8c1e-5a4d-4c6b-9e7f-1a2b3c4d5e6f"


def fixed_clock() -> datetime:
    return NOW


def make_message(event_id: str = EVENT_ID) -> str:
    return json.dumps(
        {
            "event_id": event_id,
            "event_type": "page_view",
            "event_time": "2026-12-09T10:00:00+00:00",
            "user_id": "u1",
            "session_id": "s1",
            "product_id": "p1",
            "price": 9.99,
            "device": "mobile",
            "country": "IN",
            "schema_version": 2,
        }
    )


def test_valid_message_gives_its_event_id() -> None:
    assert extract_event_id(make_message()) == EVENT_ID


def test_not_json_gives_none() -> None:
    assert extract_event_id("not json") is None


def test_missing_fields_give_none() -> None:
    assert extract_event_id(json.dumps({"event_id": EVENT_ID})) is None


def test_null_message_gives_none() -> None:
    assert extract_event_id(None) is None


def write_input(folder: Path, name: str, texts: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("".join(f"{text}\n" for text in texts), encoding="utf-8")


def run_once(spark: SparkSession, input_dir: Path, output: Path, checkpoint: Path) -> None:
    from stream_job import start_query

    query = start_query(
        spark, input_dir, output, checkpoint, clock=fixed_clock, watermark_delay="10 minutes"
    )
    assert query.awaitTermination(180)


def counts(spark: SparkSession, output: Path) -> tuple[int, int]:
    valid = spark.read.parquet(str(output / "valid")).count()
    dead = spark.read.parquet(str(output / "dead_letter")).count()
    return valid, dead


def test_repeats_inside_and_across_runs_are_dropped_dead_letters_are_kept(
    spark: SparkSession, tmp_path: Path
) -> None:
    ids = [str(uuid.uuid4()) for _ in range(6)]
    good = [make_message(item) for item in ids]
    bad = ["not json"] * 3  # identical on purpose: none may be collapsed
    input_dir, output, checkpoint = tmp_path / "in", tmp_path / "out", tmp_path / "ckpt"

    write_input(input_dir, "part-1.jsonl", good + [good[0], good[1]] + bad)
    run_once(spark, input_dir, output, checkpoint)
    assert counts(spark, output) == (6, 3)  # 2 repeats in the same batch dropped

    write_input(input_dir, "part-2.jsonl", good)  # full replay in a NEW batch
    run_once(spark, input_dir, output, checkpoint)
    assert counts(spark, output) == (6, 3)  # nothing new


def test_new_ids_after_a_replay_still_get_through(spark: SparkSession, tmp_path: Path) -> None:
    first = [make_message(str(uuid.uuid4())) for _ in range(4)]
    second = [make_message(str(uuid.uuid4())) for _ in range(3)]
    input_dir, output, checkpoint = tmp_path / "in", tmp_path / "out", tmp_path / "ckpt"

    write_input(input_dir, "part-1.jsonl", first)
    run_once(spark, input_dir, output, checkpoint)
    write_input(input_dir, "part-2.jsonl", first + second)
    run_once(spark, input_dir, output, checkpoint)
    assert counts(spark, output) == (7, 0)


def test_very_late_event_is_kept_not_dropped(spark: SparkSession, tmp_path: Path) -> None:
    """Guards ADR-011: the watermark is on arrival time. An event-time watermark would drop this."""
    fresh = make_message(str(uuid.uuid4()))
    late_data = json.loads(make_message(str(uuid.uuid4())))
    late_data["event_time"] = "2026-12-09T09:40:00+00:00"  # 20 minutes older than the fresh one
    input_dir, output, checkpoint = tmp_path / "in", tmp_path / "out", tmp_path / "ckpt"

    write_input(input_dir, "part-1.jsonl", [fresh])
    run_once(spark, input_dir, output, checkpoint)
    write_input(input_dir, "part-2.jsonl", [json.dumps(late_data)])
    run_once(spark, input_dir, output, checkpoint)
    assert counts(spark, output) == (2, 0)


def write_json_input(folder: Path, name: str, rows: list[tuple[str, str]]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"value": text, "message_id": mid}) for text, mid in rows]
    (folder / name).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def run_once_with_message_id(
    spark: SparkSession, input_dir: Path, output: Path, checkpoint: Path
) -> None:
    from stream_job import start_stream_query

    stream = spark.readStream.schema("value string, message_id string").json(str(input_dir))
    query = start_stream_query(
        stream,
        output,
        checkpoint,
        clock=fixed_clock,
        watermark_delay="10 minutes",
        message_id_column="message_id",
    )
    assert query.awaitTermination(180)


def test_redelivered_malformed_message_lands_once(spark: SparkSession, tmp_path: Path) -> None:
    """Ticket #94: a redelivery keeps its message_id, so it must not add a dead-letter row."""
    rows = [(make_message(str(uuid.uuid4())), "m1"), ("not json", "m2"), ("not json", "m3")]
    input_dir, output, checkpoint = tmp_path / "in", tmp_path / "out", tmp_path / "ckpt"

    write_json_input(input_dir, "part-1.jsonl", rows)
    run_once_with_message_id(spark, input_dir, output, checkpoint)
    assert counts(spark, output) == (1, 2)  # same text, two messages: both kept

    write_json_input(input_dir, "part-2.jsonl", rows)  # redelivery: same message ids
    run_once_with_message_id(spark, input_dir, output, checkpoint)
    assert counts(spark, output) == (1, 2)
    dead = spark.read.parquet(str(output / "dead_letter")).collect()
    assert sorted(row.message_id for row in dead) == ["m2", "m3"]
