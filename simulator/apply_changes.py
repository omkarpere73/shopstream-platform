"""Apply the OLTP change log to Postgres and check the result (ticket #102).

    PGHOST=... PGPORT=... PGUSER=... PGPASSWORD=... PGDATABASE=... \
      python simulator/apply_changes.py --changes /tmp/oltp/changes.jsonl \
      --init-schema --apply --verify

The connection comes from the standard PG* environment variables, so no password is ever
in the repo or on the command line. Each change is its own transaction, so a change stream
sees changes at different commit times, as in a real application.

Rerunning the same file is safe: inserts and updates are upserts, a delete of a missing
row does nothing. The final rows are the same, but a rerun writes the intermediate states
again, so CDC will see them again.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from psycopg import Connection

Change = dict[str, Any]
Row = dict[str, Any]
SCHEMA_FILE = Path(__file__).parent / "schema.sql"


@dataclass(frozen=True)
class TableSpec:
    """Table, key and columns. Names come from here, never from the change file."""

    name: str
    key: str
    columns: tuple[str, ...]


TABLES: dict[str, TableSpec] = {
    "customers": TableSpec(
        "customers",
        "customer_id",
        (
            "customer_id",
            "full_name",
            "email",
            "phone",
            "address",
            "city",
            "state",
            "created_at",
            "updated_at",
        ),
    ),
    "orders": TableSpec(
        "orders",
        "order_id",
        ("order_id", "customer_id", "status", "total_amount", "created_at", "updated_at"),
    ),
}
TIMESTAMP_COLUMNS = frozenset({"created_at", "updated_at"})


def load_changes(path: Path) -> list[Change]:
    """Read changes.jsonl. Refuse a file whose change_id values do not strictly increase."""
    changes = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    ids = [int(change["change_id"]) for change in changes]
    if any(later <= earlier for earlier, later in zip(ids, ids[1:], strict=False)):
        raise ValueError("change_id values must strictly increase; applying them would reorder")
    return changes


def build_statement(change: Change) -> tuple[str, Row]:
    """SQL text with %(name)s placeholders and the parameters for one change.

    Values are always parameters. Only whitelisted table and column names enter the text.
    """
    spec = TABLES.get(str(change["table"]))
    if spec is None:
        raise ValueError(f"unknown table: {change['table']!r}")
    operation = change["op"]
    if operation == "delete":
        return f"DELETE FROM {spec.name} WHERE {spec.key} = %(key)s", {"key": change["key"]}
    if operation not in ("insert", "update"):
        raise ValueError(f"unknown operation: {operation!r}")
    row = change["row"]
    if not isinstance(row, dict) or set(row) != set(spec.columns):
        raise ValueError(f"{spec.name} row must have exactly the columns {spec.columns}")
    columns = ", ".join((*spec.columns, "applied_at"))
    values = ", ".join((*(f"%({column})s" for column in spec.columns), "clock_timestamp()"))
    updates = ", ".join(
        [f"{column} = EXCLUDED.{column}" for column in spec.columns if column != spec.key]
        + ["applied_at = clock_timestamp()"]
    )
    sql = (
        f"INSERT INTO {spec.name} ({columns}) VALUES ({values}) "
        f"ON CONFLICT ({spec.key}) DO UPDATE SET {updates}"
    )
    return sql, dict(row)


def final_state(changes: Sequence[Change]) -> dict[str, dict[int, Row]]:
    """What each table should hold after all changes: the answer key for the check."""
    state: dict[str, dict[int, Row]] = {name: {} for name in TABLES}
    for change in changes:
        table = state[str(change["table"])]
        key = int(change["key"])
        if change["op"] == "delete":
            table.pop(key, None)
        else:
            table[key] = dict(change["row"])
    return state


def normalise_row(table: str, row: Row) -> Row:
    """Same types as the database returns: aware datetimes, Decimal amounts."""
    result: Row = {}
    for column in TABLES[table].columns:
        value = row[column]
        if column in TIMESTAMP_COLUMNS and isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        elif column == "total_amount":
            value = Decimal(str(value))
        result[column] = value
    return result


def compare(expected: dict[int, Row], actual: dict[int, Row], limit: int = 5) -> list[str]:
    """Differences between two tables keyed by primary key. An empty list means equal."""
    problems: list[str] = []
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    different = sorted(key for key in set(expected) & set(actual) if expected[key] != actual[key])
    for label, keys in (("missing", missing), ("extra", extra), ("different", different)):
        if keys:
            problems.append(f"{len(keys)} {label}, first keys {keys[:limit]}")
    return problems


def apply_changes(connection: "Connection", changes: Sequence[Change]) -> int:
    """Run every change in order, each in its own transaction (autocommit connection)."""
    for change in changes:
        sql, params = build_statement(change)
        connection.execute(sql, params)
    return len(changes)


def read_table(connection: "Connection", table: str) -> dict[int, Row]:
    """All rows of a table, keyed by primary key, without applied_at."""
    spec = TABLES[table]
    columns = ", ".join(spec.columns)
    cursor = connection.execute(f"SELECT {columns} FROM {spec.name} ORDER BY {spec.key}")
    rows = (dict(zip(spec.columns, values, strict=True)) for values in cursor.fetchall())
    return {int(row[spec.key]): row for row in rows}


def verify(connection: "Connection", changes: Sequence[Change]) -> list[str]:
    """Compare the database with the answer key. Also fails if the answer key is empty."""
    expected_state = final_state(changes)
    problems: list[str] = []
    for table in TABLES:
        expected = {key: normalise_row(table, row) for key, row in expected_state[table].items()}
        actual = read_table(connection, table)
        print(f"{table}: {len(actual)} in the database, {len(expected)} expected")
        if not expected:
            problems.append(f"{table}: the answer key is empty, nothing to compare")
        problems += [f"{table}: {problem}" for problem in compare(expected, actual)]
    return problems


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Apply and verify the OLTP change log.")
    parser.add_argument("--changes", type=Path, required=True)
    parser.add_argument("--init-schema", action="store_true", help="create the tables if missing")
    parser.add_argument("--apply", action="store_true", help="apply every change in order")
    parser.add_argument("--verify", action="store_true", help="compare the database to the log")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Exit 0 on success, 1 if verification finds a difference, 2 for no action requested."""
    import psycopg  # imported here so the pure functions work without a driver

    args = build_parser().parse_args(argv)
    if not (args.init_schema or args.apply or args.verify):
        print("error: pick at least one of --init-schema, --apply, --verify", file=sys.stderr)
        return 2
    changes = load_changes(args.changes)
    with psycopg.connect("", autocommit=True) as connection:
        if args.init_schema:
            connection.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
            print("schema ready")
        if args.apply:
            print(f"applied {apply_changes(connection, changes)} changes")
        if args.verify:
            problems = verify(connection, changes)
            if problems:
                print("MISMATCH: " + "; ".join(problems))
                return 1
            print("RESULT: database matches the change log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
