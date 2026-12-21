from typing import Any

import pytest
from apply_changes import build_statement
from measure_cdc_latency import (
    PROBE_BASE_ID,
    is_visible,
    measure,
    probe_change,
    probe_sql,
    summarise,
)


class FakeConnection:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def execute(self, sql: str, params: dict[str, Any]) -> None:
        self.statements.append(sql.split()[0])


def test_probe_changes_are_valid_for_the_applier() -> None:
    for operation in ("insert", "update", "delete"):
        sql, params = build_statement(probe_change(2, operation))
        assert sql
        assert params


def test_probe_ids_stay_far_from_simulator_ids() -> None:
    assert probe_change(1, "insert")["key"] == PROBE_BASE_ID + 1
    assert PROBE_BASE_ID > 1_000_000


def test_visibility_rules() -> None:
    assert is_visible("insert", 1, [{"full_name": "probe 1 insert"}])
    assert not is_visible("insert", 1, [])
    assert not is_visible("update", 1, [{"full_name": "probe 1 insert"}])
    assert is_visible("update", 1, [{"full_name": "probe 1 update"}])
    assert is_visible("delete", 1, [])
    assert not is_visible("delete", 1, [{"full_name": "probe 1 update"}])


def test_probe_sql_names_the_customer_table() -> None:
    sql = probe_sql(3, "shopstream-dev", "bronze_cdc")
    assert sql.endswith(f"public_customers` WHERE customer_id = {PROBE_BASE_ID + 3}")


def test_measure_waits_for_each_change_and_records_seconds() -> None:
    connection = FakeConnection()
    now = {"t": 0.0}
    seen: dict[str, int] = {"polls": 0}
    state = {"step": 0}
    names = ["probe 1 insert", "probe 1 update", None]

    def fetch(round_number: int) -> list[dict[str, Any]]:
        seen["polls"] += 1
        name = names[state["step"]]
        if seen["polls"] % 2 == 1:  # first poll after each write: not visible yet
            return [{"full_name": "stale"}] if name else [{"full_name": "stale"}]
        state["step"] = min(state["step"] + 1, 2)
        return [{"full_name": name}] if name else []

    def sleep(seconds: float) -> None:
        now["t"] += seconds

    results = measure(connection, fetch, 1, 100, 5, lambda: now["t"], sleep)  # type: ignore[arg-type]
    assert [op for op, _, _ in results] == ["insert", "update", "delete"]
    assert all(seconds == 5 for _, _, seconds in results)
    assert connection.statements == ["INSERT", "INSERT", "DELETE"]


def test_measure_times_out_when_a_change_never_appears() -> None:
    now = {"t": 0.0}

    def sleep(seconds: float) -> None:
        now["t"] += seconds

    with pytest.raises(TimeoutError):
        measure(FakeConnection(), lambda n: [], 1, 20, 5, lambda: now["t"], sleep)  # type: ignore[arg-type]


def test_summary_has_one_line_per_operation_and_an_overall_max() -> None:
    results = [("insert", 1, 4.0), ("insert", 2, 8.0), ("update", 1, 6.0), ("delete", 1, 10.0)]
    lines = summarise(results)
    assert lines[0] == "LATENCY_SUMMARY op=insert n=2 min=4.0 median=6.0 max=8.0"
    assert lines[-1] == "LATENCY_SUMMARY all n=4 max=10.0"
