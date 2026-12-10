"""Spark tests for streaming/spark_validation.py (ticket #77).

These need pyspark and JDK 21 (see docs/local-spark.md). In the main .venv, which has no
pyspark, every test here is skipped, so the normal test run stays fast.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

STREAMING_DIR = Path(__file__).resolve().parent
SIMULATOR_DIR = STREAMING_DIR.parent / "simulator"
NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def spark() -> Iterator[SparkSession]:
    pytest.importorskip("pyspark")
    if not os.environ.get("JAVA_HOME"):
        pytest.fail("JAVA_HOME is not set. Point it at JDK 21 (see docs/local-spark.md).")
    # Spark workers are separate Python processes: give them this folder and this Python.
    existing = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = str(STREAMING_DIR) + (os.pathsep + existing if existing else "")
    os.environ["PYSPARK_PYTHON"] = sys.executable
    from pyspark.sql import SparkSession as Session

    session = (
        Session.builder.master("local[2]")
        .appName("shopstream-tests")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "2")
        .getOrCreate()
    )
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def simulator_sends() -> list[tuple[str, str]]:
    """Real sends (kind, text) from the simulator: seed 7, 1000 events."""
    if str(SIMULATOR_DIR) not in sys.path:
        sys.path.insert(0, str(SIMULATOR_DIR))
    from event_generator import generate_events
    from send_plan import build_send_plan

    start = datetime(2026, 10, 27, 10, 0, tzinfo=UTC)
    events = generate_events(seed=7, count=1000, start=start, step=timedelta(seconds=1))
    return [(send.kind, send.text) for send in build_send_plan(events, seed=7)]


def test_accounting_rule_on_simulator_sends(spark: SparkSession) -> None:
    from spark_validation import split_messages

    sends = simulator_sends()
    frame = spark.createDataFrame([(text,) for _, text in sends], "raw string")
    valid, dead = split_messages(frame, "raw", NOW)
    malformed = sorted(text for kind, text in sends if kind == "malformed")
    assert malformed
    assert valid.count() + dead.count() == len(sends)
    assert dead.count() == len(malformed)
    assert sorted(row.raw_payload for row in dead.collect()) == malformed
    assert valid.count() == len(sends) - len(malformed)


def test_valid_rows_are_typed(spark: SparkSession) -> None:
    from spark_validation import VALID_COLUMNS, split_messages

    first_valid = next(text for kind, text in simulator_sends() if kind == "valid")
    valid, _ = split_messages(spark.createDataFrame([(first_valid,)], "raw string"), "raw", NOW)
    assert tuple(valid.columns) == VALID_COLUMNS
    types = dict(valid.dtypes)
    assert types["event_time"] == "timestamp"
    assert types["schema_version"] == "int"
    assert types["price"] == "string"
    assert valid.filter("event_time IS NULL").count() == 0


def test_null_and_empty_messages_go_to_dead_letter(spark: SparkSession) -> None:
    from spark_validation import split_messages

    good = next(text for kind, text in simulator_sends() if kind == "valid")
    frame = spark.createDataFrame([(None,), ("",), (good,)], "raw string")
    valid, dead = split_messages(frame, "raw", NOW)
    assert valid.count() == 1
    payloads = sorted((row.raw_payload for row in dead.collect()), key=lambda value: value or "")
    assert payloads == [None, ""]


def test_dead_letter_columns_match_adr_008(spark: SparkSession) -> None:
    from spark_validation import split_messages

    raw = json.dumps({"event_id": "abc"})
    _, dead = split_messages(spark.createDataFrame([(raw,)], "raw string"), "raw", NOW)
    assert dead.columns == ["raw_payload", "error_reason", "ingestion_time"]
    row = dead.collect()[0]
    assert row.raw_payload == raw
    assert row.error_reason.startswith("missing fields")
    assert row.ingestion_time is not None


def test_naive_ingestion_time_is_refused(spark: SparkSession) -> None:
    from spark_validation import split_messages

    frame = spark.createDataFrame([("x",)], "raw string")
    with pytest.raises(ValueError):
        split_messages(frame, "raw", datetime(2026, 12, 7, 10, 0))


def test_message_id_is_carried_into_both_outputs(spark: SparkSession) -> None:
    from spark_validation import split_messages

    good = next(text for kind, text in simulator_sends() if kind == "valid")
    frame = spark.createDataFrame([(good, "m1"), ("not json", "m2")], "raw string, mid string")
    valid, dead = split_messages(frame, "raw", NOW, id_column="mid")
    assert valid.columns[-1] == "message_id"
    assert [row.message_id for row in valid.collect()] == ["m1"]
    assert [row.message_id for row in dead.collect()] == ["m2"]
