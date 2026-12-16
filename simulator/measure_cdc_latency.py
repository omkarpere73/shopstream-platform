"""Measure how long a change takes to show up in BigQuery (goal G3, ticket #106).

Each round inserts, updates and then deletes one probe customer in Postgres and polls BigQuery
until the change is visible. The clock starts when the Postgres commit returns and stops when
a poll sees the change, so every number includes the bq query time (a few seconds) and the
poll interval. It is an upper bound on the real lag, measured on one laptop clock.
"""

import argparse
import statistics
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from apply_changes import Change, build_statement
from verify_bigquery import NAME, bq_table, run_bq

if TYPE_CHECKING:
    from psycopg import Connection

PROBE_BASE_ID = 9_000_000
STAMP = "2026-12-12T00:00:00.000Z"
OPERATIONS = ("insert", "update", "delete")


def probe_change(round_number: int, operation: str) -> Change:
    """One probe change for a customer id far above the simulator's ids."""
    customer_id = PROBE_BASE_ID + round_number
    if operation == "delete":
        return {"table": "customers", "op": "delete", "key": customer_id, "row": None}
    row = {
        "customer_id": customer_id,
        "full_name": f"probe {round_number} {operation}",
        "email": f"probe{round_number}@example.com",
        "phone": "+910000000000",
        "address": "1 Probe Road",
        "city": "Pune",
        "state": "MH",
        "created_at": STAMP,
        "updated_at": STAMP,
    }
    return {"table": "customers", "op": operation, "key": customer_id, "row": row}


def probe_sql(round_number: int, project: str, dataset: str) -> str:
    """Query that returns the probe's full_name, or no row when it does not exist."""
    for part in (project, dataset):
        if not NAME.fullmatch(part):
            raise ValueError(f"bad name: {part!r}")
    customer_id = PROBE_BASE_ID + round_number
    table = f"`{project}.{dataset}.{bq_table('customers')}`"
    return f"SELECT full_name FROM {table} WHERE customer_id = {customer_id}"


def is_visible(operation: str, round_number: int, rows: Sequence[dict[str, Any]]) -> bool:
    """Has BigQuery caught up with this probe operation?"""
    if operation == "delete":
        return len(rows) == 0
    return any(row.get("full_name") == f"probe {round_number} {operation}" for row in rows)


def summarise(results: Sequence[tuple[str, int, float]]) -> list[str]:
    """One line per operation: count, min, median, max (seconds)."""
    lines = []
    for operation in OPERATIONS:
        values = [seconds for op, _, seconds in results if op == operation]
        if values:
            lines.append(
                f"LATENCY_SUMMARY op={operation} n={len(values)} min={min(values):.1f}"
                f" median={statistics.median(values):.1f} max={max(values):.1f}"
            )
    everything = [seconds for _, _, seconds in results]
    if everything:
        lines.append(f"LATENCY_SUMMARY all n={len(everything)} max={max(everything):.1f}")
    return lines


def measure(
    connection: "Connection",
    fetch: Callable[[int], list[dict[str, Any]]],
    rounds: int,
    timeout_s: float,
    interval_s: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> list[tuple[str, int, float]]:
    """Run the probes. Raises TimeoutError if a change never shows up."""
    results: list[tuple[str, int, float]] = []
    for round_number in range(1, rounds + 1):
        for operation in OPERATIONS:
            sql, params = build_statement(probe_change(round_number, operation))
            connection.execute(sql, params)
            start = clock()
            while not is_visible(operation, round_number, fetch(round_number)):
                if clock() - start > timeout_s:
                    raise TimeoutError(f"{operation} round {round_number} not visible in time")
                sleep(interval_s)
            seconds = clock() - start
            results.append((operation, round_number, seconds))
            print(f"LATENCY op={operation} round={round_number} seconds={seconds:.1f}", flush=True)
    return results


def main(argv: Sequence[str] | None = None) -> int:
    import psycopg

    parser = argparse.ArgumentParser(description="Measure CDC latency with probe rows.")
    parser.add_argument("--project", required=True)
    parser.add_argument("--location", required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--timeout-seconds", type=float, default=600)
    parser.add_argument("--interval-seconds", type=float, default=3)
    args = parser.parse_args(argv)

    def fetch(round_number: int) -> list[dict[str, Any]]:
        sql = probe_sql(round_number, args.project, args.dataset)
        return run_bq(sql, args.project, args.location)

    with psycopg.connect("", autocommit=True) as connection:
        results = measure(
            connection, fetch, args.rounds, args.timeout_seconds, args.interval_seconds
        )
    print("\n".join(summarise(results)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
