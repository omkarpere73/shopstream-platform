import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from apply_changes import (
    SCHEMA_FILE,
    TABLES,
    build_statement,
    compare,
    final_state,
    load_changes,
    normalise_row,
)
from order_generator import generate_changes

START = datetime(2026, 10, 27, 10, tzinfo=UTC)
CUSTOMER = {
    "customer_id": 1,
    "full_name": "Isha Patil",
    "email": "customer1@example.com",
    "phone": "+919999999999",
    "address": "1 MG Road",
    "city": "Pune",
    "state": "MH",
    "created_at": "2026-10-27T10:00:00.000Z",
    "updated_at": "2026-10-27T10:00:00.000Z",
}


def change(op: str, row: dict[str, object] | None = None) -> dict[str, object]:
    return {"change_id": 1, "table": "customers", "op": op, "key": 1, "row": row}


def test_insert_and_update_are_the_same_parameterised_upsert() -> None:
    sql, params = build_statement(change("insert", CUSTOMER))
    assert sql == build_statement(change("update", CUSTOMER))[0]
    assert "ON CONFLICT (customer_id) DO UPDATE SET" in sql
    assert "%(email)s" in sql
    assert "customer1@example.com" not in sql
    assert params["email"] == "customer1@example.com"


def test_delete_is_a_parameterised_delete() -> None:
    assert build_statement(change("delete")) == (
        "DELETE FROM customers WHERE customer_id = %(key)s",
        {"key": 1},
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"table": "payments", "op": "delete", "key": 1, "row": None},
        {"table": "customers", "op": "truncate", "key": 1, "row": None},
        {"table": "customers", "op": "insert", "key": 1, "row": {"customer_id": 1}},
        {"table": "customers", "op": "insert", "key": 1, "row": {**CUSTOMER, "extra": "x"}},
    ],
)
def test_bad_changes_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        build_statement(bad)


def test_out_of_order_change_ids_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "changes.jsonl"
    lines = [{"change_id": 2}, {"change_id": 1}]
    path.write_text("\n".join(json.dumps(line) for line in lines))
    with pytest.raises(ValueError):
        load_changes(path)


def test_final_state_of_seed_7_matches_the_recorded_counts() -> None:
    # Weekly log: customers insert 92, delete 31; orders insert 144 (seed 7, 500 changes).
    changes = generate_changes(7, 500, START, timedelta(seconds=1))
    state = final_state(changes)
    assert len(state["customers"]) == 92 - 31
    assert len(state["orders"]) == 144
    assert {row["status"] for row in state["orders"].values()} <= {
        "placed",
        "paid",
        "shipped",
        "delivered",
        "refunded",
    }


def test_replaying_the_log_twice_gives_the_same_final_state() -> None:
    changes = generate_changes(7, 200, START, timedelta(seconds=1))
    assert final_state([*changes, *changes]) == final_state(changes)


def test_normalise_row_uses_database_types() -> None:
    row = normalise_row(
        "orders",
        {
            "order_id": 1,
            "customer_id": 1,
            "status": "placed",
            "total_amount": "100.00",
            "created_at": "2026-10-27T10:00:00.000Z",
            "updated_at": "2026-10-27T10:00:01.000Z",
        },
    )
    assert row["total_amount"] == Decimal("100.00")
    assert row["created_at"] == START


def test_compare_reports_missing_extra_and_different_rows() -> None:
    expected = {1: {"a": 1}, 2: {"a": 2}, 3: {"a": 3}}
    actual = {1: {"a": 1}, 3: {"a": 9}, 4: {"a": 4}}
    problems = compare(expected, actual)
    assert problems == [
        "1 missing, first keys [2]",
        "1 extra, first keys [4]",
        "1 different, first keys [3]",
    ]
    assert compare(expected, expected) == []


def test_schema_file_has_every_column_the_applier_writes() -> None:
    schema = SCHEMA_FILE.read_text()
    for spec in TABLES.values():
        assert f"CREATE TABLE IF NOT EXISTS {spec.name}" in schema
        for column in spec.columns:
            assert column in schema
