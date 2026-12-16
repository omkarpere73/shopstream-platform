import pytest
from setup_replication import check_identifier, grant_statements, publication_statement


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
