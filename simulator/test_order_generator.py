"""Tests for simulator/order_generator.py (issue #61)."""

import copy
from datetime import UTC, datetime, timedelta

import pytest
from order_generator import STATUS_FLOW, Change, format_change_time, generate_changes

START = datetime(2026, 10, 27, 10, 0, tzinfo=UTC)
STEP = timedelta(seconds=1)


def _run(seed: int = 7, count: int = 500) -> list[Change]:
    return generate_changes(seed, count, START, STEP)


def test_same_seed_gives_same_changes() -> None:
    assert _run(7) == _run(7)


def test_different_seed_gives_different_changes() -> None:
    assert _run(7) != _run(8)


def test_count_and_numbering() -> None:
    changes = _run(7, 50)
    assert len(changes) == 50
    assert [c["change_id"] for c in changes] == list(range(1, 51))


def test_first_change_is_a_customer_insert() -> None:
    first = _run(7, 5)[0]
    assert (first["table"], first["op"], first["key"]) == ("customers", "insert", 1)


def test_times_are_utc_text_one_step_apart() -> None:
    changes = _run(7, 3)
    assert changes[0]["change_time"] == "2026-10-27T10:00:00.000Z"
    assert changes[1]["change_time"] == "2026-10-27T10:00:01.000Z"


def test_naive_time_is_rejected() -> None:
    with pytest.raises(ValueError):
        format_change_time(datetime(2026, 10, 27, 10, 0))


def test_order_status_only_moves_one_step_forward() -> None:
    last_status: dict[int, str] = {}
    for change in _run(7, 2000):
        if change["table"] != "orders":
            continue
        key = int(change["key"])
        status = str(change["row"]["status"])
        if change["op"] == "insert":
            assert status == STATUS_FLOW[0]
        else:
            assert STATUS_FLOW.index(status) == STATUS_FLOW.index(last_status[key]) + 1
        last_status[key] = status


def test_all_operations_happen_in_a_long_run() -> None:
    seen = {(c["table"], c["op"]) for c in _run(7, 2000)}
    assert ("customers", "insert") in seen
    assert ("customers", "update") in seen
    assert ("customers", "delete") in seen
    assert ("orders", "insert") in seen
    assert ("orders", "update") in seen


def test_deleted_customer_has_no_orders_and_a_delete_has_no_row() -> None:
    customers_with_orders: set[int] = set()
    deleted = 0
    for change in _run(7, 2000):
        if change["table"] == "orders" and change["op"] == "insert":
            customers_with_orders.add(int(change["row"]["customer_id"]))
        if change["table"] == "customers" and change["op"] == "delete":
            deleted += 1
            assert change["row"] is None
            assert int(change["key"]) not in customers_with_orders
    assert deleted > 0


def test_orders_only_reference_customers_that_exist() -> None:
    alive: set[int] = set()
    for change in _run(7, 2000):
        if change["table"] == "customers":
            if change["op"] == "insert":
                alive.add(int(change["key"]))
            elif change["op"] == "delete":
                alive.discard(int(change["key"]))
        elif change["op"] == "insert":
            assert int(change["row"]["customer_id"]) in alive


def test_old_log_lines_do_not_change_when_later_changes_happen() -> None:
    short = _run(7, 100)
    snapshot = copy.deepcopy(short)
    longer = _run(7, 2000)
    assert longer[:100] == snapshot
    assert short == snapshot
