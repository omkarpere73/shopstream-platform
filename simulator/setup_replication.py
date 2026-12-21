"""Prepare Postgres for Datastream: grants, publication, replication slot (ticket #106).

    PGHOST=... PGUSER=postgres PGPASSWORD=... PGDATABASE=... \
      python simulator/setup_replication.py --datastream-user datastream \
      --publication shopstream_pub --slot shopstream_slot

Follows the Datastream guide for Cloud SQL for PostgreSQL (docs read 12 Dec 2026): a user with
REPLICATION and SELECT, a publication for the replicated tables, a pgoutput logical slot.
Safe to rerun: an existing publication or slot is left alone. Names are checked against a
strict pattern because SQL identifiers cannot be sent as parameters.
"""

import argparse
import re
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING

from apply_changes import TABLES

if TYPE_CHECKING:
    from psycopg import Connection

IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
SCHEMA = "public"


def check_identifier(name: str) -> str:
    """Return the name if it is a plain lowercase SQL identifier, else raise."""
    if not IDENTIFIER.fullmatch(name):
        raise ValueError(f"not a plain lowercase identifier: {name!r}")
    return name


def grant_statements(datastream_user: str) -> list[str]:
    """The privileges Datastream needs (REPLICATION, USAGE, SELECT now and later)."""
    user = check_identifier(datastream_user)
    return [
        f"ALTER USER {user} WITH REPLICATION",
        f"GRANT USAGE ON SCHEMA {SCHEMA} TO {user}",
        f"GRANT SELECT ON ALL TABLES IN SCHEMA {SCHEMA} TO {user}",
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT SELECT ON TABLES TO {user}",
    ]


def connecting_user_statement(connecting_user: str) -> str:
    """Datastream guide prerequisite: the user that creates the slot needs REPLICATION."""
    return f"ALTER USER {check_identifier(connecting_user)} WITH REPLICATION"


def publication_statement(publication: str) -> str:
    """Publication for the replicated tables only, which keeps the load low (docs advice)."""
    tables = ", ".join(f"{SCHEMA}.{table}" for table in TABLES)
    return f"CREATE PUBLICATION {check_identifier(publication)} FOR TABLE {tables}"


def prepare(connection: "Connection", user: str, publication: str, slot: str) -> list[str]:
    """Run the setup. Returns a list of lines describing what exists afterwards."""
    check_identifier(slot)
    wal_level = connection.execute("SHOW wal_level").fetchone()
    if wal_level is None or wal_level[0] != "logical":
        raise RuntimeError(f"wal_level is {wal_level}, expected logical (is the flag set?)")
    current = connection.execute("SELECT current_user").fetchone()
    if current is None:
        raise RuntimeError("could not read current_user")
    connection.execute(connecting_user_statement(current[0]))
    for statement in grant_statements(user):
        connection.execute(statement)
    exists = connection.execute("SELECT 1 FROM pg_publication WHERE pubname = %s", (publication,))
    if exists.fetchone() is None:
        connection.execute(publication_statement(publication))
    has_slot = connection.execute(
        "SELECT 1 FROM pg_replication_slots WHERE slot_name = %s", (slot,)
    )
    if has_slot.fetchone() is None:
        connection.execute("SELECT pg_create_logical_replication_slot(%s, 'pgoutput')", (slot,))
    pub_rows = connection.execute(
        "SELECT tablename FROM pg_publication_tables WHERE pubname = %s ORDER BY tablename",
        (publication,),
    ).fetchall()
    slot_rows = connection.execute(
        "SELECT plugin, slot_type FROM pg_replication_slots WHERE slot_name = %s", (slot,)
    ).fetchall()
    return [
        f"wal_level: {wal_level[0]}",
        f"publication {publication}: {[row[0] for row in pub_rows]}",
        f"slot {slot}: {[tuple(row) for row in slot_rows]}",
    ]


def main(argv: Sequence[str] | None = None) -> int:
    import psycopg  # imported here so the pure functions work without a driver

    parser = argparse.ArgumentParser(description="Prepare Postgres for Datastream.")
    parser.add_argument("--datastream-user", required=True)
    parser.add_argument("--publication", required=True)
    parser.add_argument("--slot", required=True)
    args = parser.parse_args(argv)
    with psycopg.connect("", autocommit=True) as connection:
        try:
            lines = prepare(connection, args.datastream_user, args.publication, args.slot)
        except (RuntimeError, ValueError) as error:
            print(f"STOP: {error}", file=sys.stderr)
            return 1
    print("\n".join(lines))
    print("RESULT: replication is ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
