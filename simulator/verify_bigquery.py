"""Compare the BigQuery CDC tables with the change log (ticket #106).

    python simulator/verify_bigquery.py --changes changes.jsonl --project shopstream-dev \
      --location asia-south1 --dataset bronze_cdc --timeout-seconds 600

Uses the bq command line tool, so there is no new Python dependency. Datastream names each
table SCHEMA_TABLE in a single target dataset, for example public_customers. Timestamps are
formatted in SQL as the change log writes them, so both sides compare as the same text.
With a timeout the check polls until the tables match or time runs out.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from apply_changes import (
    TABLES,
    TIMESTAMP_COLUMNS,
    Row,
    compare,
    final_state,
    load_changes,
    normalise_row,
)

NAME = re.compile(r"^[A-Za-z0-9_-]+$")
SCHEMA = "public"
INTEGER_COLUMNS = frozenset({"customer_id", "order_id"})
Fetch = Callable[[str], list[dict[str, Any]]]


def bq_table(table: str) -> str:
    """Name Datastream gives the table in a single target dataset."""
    return f"{SCHEMA}_{table}"


def select_sql(table: str, project: str, dataset: str) -> str:
    """SELECT with timestamps and amounts written as text, in the change log's format."""
    for part in (project, dataset):
        if not NAME.fullmatch(part):
            raise ValueError(f"bad name: {part!r}")
    columns = []
    for column in TABLES[table].columns:
        if column in TIMESTAMP_COLUMNS:
            columns.append(f"FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%E3SZ', {column}) AS {column}")
        elif column == "total_amount":
            columns.append(f"CAST({column} AS STRING) AS {column}")
        else:
            columns.append(column)
    return f"SELECT {', '.join(columns)} FROM `{project}.{dataset}.{bq_table(table)}`"


def run_bq(sql: str, project: str, location: str) -> list[dict[str, Any]]:
    """Run one standard SQL query with the bq tool and return the rows as dictionaries."""
    command = [
        "bq",
        f"--project_id={project}",
        f"--location={location}",
        "--format=json",
        "query",
        "--nouse_legacy_sql",
        "--max_rows=100000",
        sql,
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    text = result.stdout.strip()
    return json.loads(text) if text else []


def parse_rows(table: str, raw_rows: Sequence[dict[str, Any]]) -> dict[int, Row]:
    """bq returns every value as text. Convert to the types normalise_row produces."""
    key = TABLES[table].key
    rows: dict[int, Row] = {}
    for raw in raw_rows:
        row = {c: int(v) if c in INTEGER_COLUMNS else v for c, v in raw.items()}
        rows[int(row[key])] = normalise_row(table, row)
    return rows


def check_once(changes: Sequence[dict[str, Any]], fetch: Fetch) -> tuple[list[str], list[str]]:
    """(problems, count lines). Problems is empty when BigQuery matches the change log."""
    expected_state = final_state(changes)
    problems: list[str] = []
    counts: list[str] = []
    for table in TABLES:
        expected = {key: normalise_row(table, row) for key, row in expected_state[table].items()}
        try:
            actual = parse_rows(table, fetch(table))
        except subprocess.CalledProcessError as error:
            first = (error.stderr or "").strip().splitlines()[-1:] or ["query failed"]
            problems.append(f"{table}: query failed ({first[0][:120]})")
            continue
        counts.append(f"{table}: {len(actual)} in BigQuery, {len(expected)} expected")
        if not expected:
            problems.append(f"{table}: the answer key is empty, nothing to compare")
        problems += [f"{table}: {problem}" for problem in compare(expected, actual)]
    return problems, counts


def wait_for_match(
    changes: Sequence[dict[str, Any]],
    fetch: Fetch,
    timeout_s: float,
    interval_s: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[float, list[str], list[str]]:
    """Check, and keep checking every interval until it matches or the timeout passes."""
    start = clock()
    while True:
        problems, counts = check_once(changes, fetch)
        elapsed = clock() - start
        if not problems or elapsed >= timeout_s:
            return elapsed, problems, counts
        print(f"  ... {elapsed:.0f} s: {'; '.join(problems)[:200]}", flush=True)
        sleep(interval_s)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare BigQuery with the change log.")
    parser.add_argument("--changes", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--location", required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--timeout-seconds", type=float, default=0)
    parser.add_argument("--interval-seconds", type=float, default=10)
    args = parser.parse_args(argv)
    changes = load_changes(args.changes)

    def fetch(table: str) -> list[dict[str, Any]]:
        return run_bq(select_sql(table, args.project, args.dataset), args.project, args.location)

    elapsed, problems, counts = wait_for_match(
        changes, fetch, args.timeout_seconds, args.interval_seconds
    )
    print("\n".join(counts))
    if problems:
        print(f"MISMATCH after {elapsed:.0f} s: " + "; ".join(problems))
        return 1
    print(f"RESULT: BigQuery matches the change log after {elapsed:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
