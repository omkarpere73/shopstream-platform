"""Shared fixtures for the streaming tests (tickets #83, #98).

spark: a local Spark session with Iceberg (iceberg_sink.ICEBERG_PACKAGE) and one Hadoop
catalog per lake layer in a temporary folder. It needs pyspark and JDK 21
(docs/local-spark.md). In the main .venv, which has no pyspark, every test that uses it is
skipped.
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
from iceberg_sink import CATALOGS, ICEBERG_PACKAGE, catalog_conf

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

STREAMING_DIR = Path(__file__).resolve().parent
SIMULATOR_DIR = STREAMING_DIR.parent / "simulator"

# The Iceberg jar must be on the classpath when the JVM starts, whichever module starts it.
os.environ.setdefault("PYSPARK_SUBMIT_ARGS", f"--packages {ICEBERG_PACKAGE} pyspark-shell")


@pytest.fixture(scope="module")
def spark(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SparkSession]:
    pytest.importorskip("pyspark")
    if not os.environ.get("JAVA_HOME"):
        pytest.fail("JAVA_HOME is not set. Run: source scripts/spark-env.sh")
    # Spark workers are separate Python processes: give them this folder and this Python.
    existing = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = str(STREAMING_DIR) + (os.pathsep + existing if existing else "")
    os.environ["PYSPARK_PYTHON"] = sys.executable
    from pyspark.sql import SparkSession as Session

    lake = tmp_path_factory.mktemp("lake")
    warehouses = {name: f"file://{lake / name}" for name in CATALOGS}
    session = (
        Session.builder.master("local[2]")
        .appName("shopstream-tests")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "2")
        .config(map=catalog_conf(warehouses))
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
