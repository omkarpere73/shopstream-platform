import pytest
from setup_replication import (
    check_identifier,
    connecting_user_statement,
    grant_statements,
    prepare,
    publication_statement,
)


def test_grants_follow_the_datastream_docs() -> None:
    assert grant_statements("datastream") == [
        "ALTER USER datastream WITH REPLICATION",
        "GRANT USAGE ON SCHEMA public TO datastream",
        "GRANT SELECT ON ALL TABLES IN SCHEMA public TO datastream",
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO datastream",
    ]


def test_publication_covers_only_the_replicated_tables() -> None:
    assert publication_statement("shopstream_pub") == (
        "CREATE PUBLICATION shopstream_pub FOR TABLE public.customers, public.orders"
    )


@pytest.mark.parametrize("bad", ["", "Bob", "a b", "x; DROP TABLE orders", "1abc", "a" * 64])
def test_unsafe_identifiers_are_refused(bad: str) -> None:
    with pytest.raises(ValueError):
        check_identifier(bad)
    with pytest.raises(ValueError):
        grant_statements(bad)


def test_connecting_user_statement_is_checked() -> None:
    assert connecting_user_statement("postgres") == "ALTER USER postgres WITH REPLICATION"
    with pytest.raises(ValueError):
        connecting_user_statement("postgres; DROP TABLE orders")


class FakeConnection:
    """Records the SQL that prepare() sends, and answers the few queries it reads."""

    def __init__(self) -> None:
        self.statements: list[str] = []
        self._last = ""

    def execute(self, sql: str, params: tuple[object, ...] = ()) -> "FakeConnection":
        self.statements.append(sql)
        self._last = sql
        return self

    def fetchone(self) -> tuple[str] | None:
        if "wal_level" in self._last:
            return ("logical",)
        if "current_user" in self._last:
            return ("postgres",)
        return None

    def fetchall(self) -> list[tuple[str, ...]]:
        return []


def test_replication_privilege_comes_before_slot_creation() -> None:
    connection = FakeConnection()
    prepare(connection, "datastream", "shopstream_pub", "shopstream_slot")  # type: ignore[arg-type]
    statements = connection.statements
    privilege = statements.index("ALTER USER postgres WITH REPLICATION")
    slot = next(i for i, s in enumerate(statements) if "pg_create_logical_replication_slot" in s)
    assert privilege < slot
