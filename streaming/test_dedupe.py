"""Stream dedupe tests (tickets #90, #94). The pure ones run anywhere; the Spark ones need Spark.

Since #98 the MERGE on event_id is the guarantee and stream dedupe is optional, so the Spark
tests check dedupe_stream on its own, through a memory sink, not through the Iceberg tables.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from dedupe import extract_event_id

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

EVENT_ID = "3f2b8c1e-5a4d-4c6b-9e7f-1a2b3c4d5e6f"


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


def test_valid_event_gives_its_event_id() -> None:
    assert extract_event_id(make_message()) == EVENT_ID


def test_not_json_gives_none() -> None:
    assert extract_event_id("not json") is None


def test_missing_fields_give_none() -> None:
    assert extract_event_id(json.dumps({"event_id": EVENT_ID})) is None


def test_null_message_gives_none() -> None:
    assert extract_event_id(None) is None


def write_json(folder: Path, name: str, rows: list[tuple[str, str]]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"value": text, "message_id": mid}) for text, mid in rows]
    (folder / name).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def dedupe_run(spark: SparkSession, input_dir: Path, checkpoint: Path) -> list[tuple[str, str]]:
    """Run dedupe_stream once over all files (one file per micro-batch); return what it kept."""
    from dedupe import dedupe_stream

    name = f"dedupe_{uuid.uuid4().hex[:12]}"
    stream = (
        spark.readStream.schema("value string, message_id string")
        .option("maxFilesPerTrigger", 1)
        .json(str(input_dir))
    )
    query = (
        dedupe_stream(stream, "value", "10 minutes", "message_id")
        .writeStream.format("memory")
        .queryName(name)
        .option("checkpointLocation", str(checkpoint))
        .trigger(availableNow=True)
        .start()
    )
    assert query.awaitTermination(180)
    return [(row.value, row.message_id) for row in spark.table(name).collect()]


def test_repeated_event_ids_are_dropped_inside_and_across_batches(
    spark: SparkSession, tmp_path: Path
) -> None:
    good = [make_message(str(uuid.uuid4())) for _ in range(6)]
    bad = ["not json"] * 3  # same text, three different messages: none may be collapsed
    part_1 = [(text, f"a{n}") for n, text in enumerate([*good, good[0], *bad])]
    part_2 = [(good[1], "b1"), (good[2], "b2")]  # republished, in a NEW batch
    write_json(tmp_path / "in", "part-1.jsonl", part_1)
    write_json(tmp_path / "in", "part-2.jsonl", part_2)
    kept = dedupe_run(spark, tmp_path / "in", tmp_path / "ckpt")
    assert len(kept) == 9
    assert sum(1 for text, _ in kept if text == "not json") == 3


def test_redelivered_invalid_message_is_kept_once(spark: SparkSession, tmp_path: Path) -> None:
    write_json(tmp_path / "in", "part-1.jsonl", [("not json", "m1"), ("not json", "m2")])
    write_json(tmp_path / "in", "part-2.jsonl", [("not json", "m1")])  # redelivery of m1
    kept = dedupe_run(spark, tmp_path / "in", tmp_path / "ckpt")
    assert sorted(mid for _, mid in kept) == ["m1", "m2"]


def test_very_late_event_is_kept_not_dropped(spark: SparkSession, tmp_path: Path) -> None:
    """Guards ADR-011: the watermark is on arrival time. An event-time watermark would drop this."""
    fresh = make_message(str(uuid.uuid4()))
    late_data = json.loads(make_message(str(uuid.uuid4())))
    late_data["event_time"] = "2026-12-09T09:40:00+00:00"  # 20 minutes older than the fresh one
    write_json(tmp_path / "in", "part-1.jsonl", [(fresh, "m1")])
    write_json(tmp_path / "in", "part-2.jsonl", [(json.dumps(late_data), "m2")])
    kept = dedupe_run(spark, tmp_path / "in", tmp_path / "ckpt")
    assert len(kept) == 2
