from collections.abc import Iterator

import pytest
from pyspark.sql import DataFrame, SparkSession
from run_skew_lab import (
    aggregate,
    build_events,
    build_products,
    hot_key_share,
    join_broadcast,
    join_plain,
    join_salted,
)


@pytest.fixture(scope="module")
def spark() -> Iterator[SparkSession]:
    session = (
        SparkSession.builder.master("local[2]")
        .appName("skew-test")
        .config("spark.sql.shuffle.partitions", "4")
        .getOrCreate()
    )
    yield session
    session.stop()


def _counts(joined: DataFrame) -> list[tuple]:
    rows = aggregate(joined).select("product_name", "n").collect()
    return sorted(tuple(r) for r in rows)


def test_hot_key_share_is_about_forty_percent(spark: SparkSession) -> None:
    share = hot_key_share(build_events(spark, 20000))
    assert 0.37 < share < 0.43


def test_all_join_variants_give_the_same_answer(spark: SparkSession) -> None:
    events, products = build_events(spark, 5000), build_products(spark)
    base = _counts(join_plain(events, products))
    for variant in (join_broadcast, join_salted):
        assert _counts(variant(events, products)) == base
