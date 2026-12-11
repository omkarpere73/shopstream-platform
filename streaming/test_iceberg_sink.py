"""Tests for iceberg_sink.py and count_lake.py (ticket #98). Pure, except the last one."""

from __future__ import annotations

import argparse

import pytest
from count_lake import build_parser as count_parser
from iceberg_sink import (
    CATALOGS,
    DEAD_LETTER_COLUMNS,
    ICEBERG_EXTENSIONS,
    SILVER_COLUMNS,
    LakeTables,
    add_lake_arguments,
    catalog_conf,
    column_names,
    create_table_statements,
    lake_warehouses,
    merge_sql,
)

WAREHOUSES = {name: f"gs://demo-{name}/lake" for name in CATALOGS}


def test_catalog_conf_has_extensions_and_one_hadoop_catalog_per_layer() -> None:
    conf = catalog_conf(WAREHOUSES)
    assert conf["spark.sql.extensions"] == ICEBERG_EXTENSIONS
    for name in CATALOGS:
        assert conf[f"spark.sql.catalog.{name}.type"] == "hadoop"
        assert conf[f"spark.sql.catalog.{name}.warehouse"] == WAREHOUSES[name]
        assert conf[f"spark.sql.catalog.{name}.cache-enabled"] == "false"


def test_catalog_conf_refuses_a_missing_warehouse() -> None:
    with pytest.raises(ValueError, match="deadletter"):
        catalog_conf({"bronze": "x", "silver": "y"})


def test_merge_is_insert_only_on_the_key() -> None:
    sql = merge_sql("silver.ns.events", "src", "event_id")
    assert "ON t.event_id = s.event_id" in sql
    assert sql.endswith("WHEN NOT MATCHED THEN INSERT *")
    assert "UPDATE" not in sql


def test_table_statements_are_idempotent_and_partitioned() -> None:
    statements = create_table_statements(LakeTables.in_namespace("ns"))
    assert all("IF NOT EXISTS" in statement for statement in statements)
    assert statements[3].startswith("CREATE TABLE IF NOT EXISTS silver.ns.events")
    assert "PARTITIONED BY (days(event_time))" in statements[3]


def test_lake_arguments_build_the_warehouse_map() -> None:
    parser = argparse.ArgumentParser()
    add_lake_arguments(parser)
    args = parser.parse_args([f"--{name}-warehouse={WAREHOUSES[name]}" for name in CATALOGS])
    assert lake_warehouses(args) == WAREHOUSES
    assert args.namespace == "clickstream"


def test_count_job_requires_the_warehouses() -> None:
    with pytest.raises(SystemExit):
        count_parser().parse_args(["--namespace", "ns"])


def test_dead_letter_columns_match_split_messages_output() -> None:
    expected = ["raw_payload", "error_reason", "ingestion_time", "message_id"]
    assert column_names(DEAD_LETTER_COLUMNS) == expected


def test_silver_columns_match_the_validator() -> None:
    pytest.importorskip("pyspark")
    from spark_validation import VALID_COLUMNS

    assert column_names(SILVER_COLUMNS) == [*VALID_COLUMNS, "message_id"]
