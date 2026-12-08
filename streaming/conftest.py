"""Shared fixtures for the streaming tests (ticket #83).

spark: a local Spark session. It needs pyspark and JDK 21 (docs/local-spark.md). In the main
.venv, which has no pyspark, every test that uses it is skipped.
sends: real simulator sends as (kind, text), seed 7, 1000 events.
"""

from __future__ import annotations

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


@pytest.fixture(scope="module")
def sends() -> list[tuple[str, str]]:
    if str(SIMULATOR_DIR) not in sys.path:
        sys.path.insert(0, str(SIMULATOR_DIR))
    from event_generator import generate_events
    from send_plan import build_send_plan

    start = datetime(2026, 10, 27, 10, 0, tzinfo=UTC)
    events = generate_events(seed=7, count=1000, start=start, step=timedelta(seconds=1))
    return [(send.kind, send.text) for send in build_send_plan(events, seed=7)]
