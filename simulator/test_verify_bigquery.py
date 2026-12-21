import subprocess
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from apply_changes import final_state
from order_generator import generate_changes
from verify_bigquery import check_once, select_sql, wait_for_match

START = datetime(2026, 10, 27, 10, tzinfo=UTC)
CHANGES = generate_changes(7, 120, START, timedelta(seconds=1))


def as_bigquery_rows(table: str) -> list[dict[str, Any]]:
    """What bq prints: every value as text, amounts without trailing zeros."""
    rows = []
    for row in final_state(CHANGES)[table].values():
        out = {key: str(value) for key, value in row.items()}
        if table == "orders":
            out["total_amount"] = str(int(float(out["total_amount"])))
        rows.append(out)
    return rows


def good_fetch(table: str) -> list[dict[str, Any]]:
    return as_bigquery_rows(table)


def test_select_sql_formats_timestamps_and_amounts_as_text() -> None:
    sql = select_sql("orders", "shopstream-dev", "bronze_cdc")
    assert "FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%E3SZ', created_at) AS created_at" in sql
    assert "CAST(total_amount AS STRING) AS total_amount" in sql
    assert sql.endswith("FROM `shopstream-dev.bronze_cdc.public_orders`")


def test_select_sql_refuses_unsafe_names() -> None:
    with pytest.raises(ValueError):
        select_sql("orders", "p`; DROP", "bronze_cdc")


def test_matching_tables_have_no_problems_and_real_counts() -> None:
    problems, counts = check_once(CHANGES, good_fetch)
    assert problems == []
    assert len(final_state(CHANGES)["customers"]) > 0
    assert len(final_state(CHANGES)["orders"]) > 0
    assert counts[0].startswith("customers: ")


def test_a_missing_row_a_wrong_value_and_a_deleted_row_that_lingers_are_found() -> None:
    def fetch(table: str) -> list[dict[str, Any]]:
        rows = as_bigquery_rows(table)
        if table == "orders":
            rows.pop(0)
            rows[0]["status"] = "refunded" if rows[0]["status"] != "refunded" else "placed"
        else:
            rows.append({**rows[0], "customer_id": "999999"})
        return rows

    problems, _ = check_once(CHANGES, fetch)
    text = "; ".join(problems)
    assert "orders: 1 missing" in text
    assert "orders: 1 different" in text
    assert "customers: 1 extra" in text


def test_an_empty_answer_key_is_a_problem_not_a_pass() -> None:
    problems, _ = check_once([], lambda table: [])
    assert any("answer key is empty" in problem for problem in problems)


def test_a_missing_table_is_reported_and_polling_continues_until_it_exists() -> None:
    calls = {"n": 0}

    def fetch(table: str) -> list[dict[str, Any]]:
        calls["n"] += 1
        if calls["n"] <= 2:  # first poll: both tables missing
            raise subprocess.CalledProcessError(1, "bq", stderr="Not found: Table")
        return as_bigquery_rows(table)

    now = {"t": 0.0}

    def clock() -> float:
        return now["t"]

    def sleep(seconds: float) -> None:
        now["t"] += seconds

    elapsed, problems, _ = wait_for_match(CHANGES, fetch, 100, 10, clock, sleep)
    assert problems == []
    assert elapsed == 10


def test_polling_gives_up_at_the_timeout() -> None:
    now = {"t": 0.0}

    def sleep(seconds: float) -> None:
        now["t"] += seconds

    elapsed, problems, _ = wait_for_match(
        CHANGES, lambda table: [], 30, 10, lambda: now["t"], sleep
    )
    assert elapsed >= 30
    assert problems
