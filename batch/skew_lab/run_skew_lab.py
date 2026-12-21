"""Skew lab: one product_id holds ~40% of events. Join to products four ways and time each.

Run locally (free, no cluster):
    python batch/skew_lab/run_skew_lab.py --rows 5000000 --out docs/skew_lab_results.md

Honest note: on a laptop all tasks run on a few cores, so the slowdown from skew is
smaller than on a real cluster. Report the numbers you measure, and say they are local.
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

HOT_PRODUCT_ID = 1
N_PRODUCTS = 1000


def build_events(
    spark: SparkSession, rows: int, hot_share: float = 0.40, seed: int = 7
) -> DataFrame:
    """Events where `hot_share` of rows have HOT_PRODUCT_ID and the rest are spread evenly."""
    r = F.rand(seed)
    other = (F.floor(F.rand(seed + 1) * (N_PRODUCTS - 1)) + 2).cast("int")
    product_id = F.when(r < hot_share, F.lit(HOT_PRODUCT_ID)).otherwise(other)
    return (
        spark.range(rows)
        .withColumn("product_id", product_id)
        .withColumn("price", (F.rand(seed + 2) * 100).cast("double"))
    )


def build_products(spark: SparkSession) -> DataFrame:
    return spark.range(1, N_PRODUCTS + 1).select(
        F.col("id").cast("int").alias("product_id"),
        F.concat(F.lit("product_"), F.col("id")).alias("product_name"),
    )


def hot_key_share(events: DataFrame) -> float:
    total = events.count()
    hot = events.filter(F.col("product_id") == HOT_PRODUCT_ID).count()
    return hot / total


def join_plain(events: DataFrame, products: DataFrame) -> DataFrame:
    return events.join(products, "product_id")


def join_broadcast(events: DataFrame, products: DataFrame) -> DataFrame:
    return events.join(F.broadcast(products), "product_id")


def join_salted(events: DataFrame, products: DataFrame, salt_buckets: int = 16) -> DataFrame:
    """Spread the hot key over `salt_buckets` partitions; replicate the small side to match."""
    salted_events = events.withColumn("salt", (F.rand(99) * salt_buckets).cast("int"))
    salts = events.sparkSession.range(salt_buckets).select(F.col("id").cast("int").alias("salt"))
    salted_products = products.crossJoin(salts)
    return salted_events.join(salted_products, ["product_id", "salt"]).drop("salt")


def aggregate(joined: DataFrame) -> DataFrame:
    return joined.groupBy("product_name").agg(
        F.count("*").alias("n"), F.sum("price").alias("revenue")
    )


@dataclass
class Result:
    name: str
    seconds: float
    groups: int
    total_rows: int


def timed(name: str, df: DataFrame) -> Result:
    start = time.perf_counter()
    # Materialize fully so the time covers the whole join + aggregation.
    rows = df.collect()
    seconds = time.perf_counter() - start
    return Result(name, seconds, len(rows), sum(r["n"] for r in rows))


def make_spark(shuffle_partitions: int) -> SparkSession:
    return (
        SparkSession.builder.master("local[*]")
        .appName("shopstream-skew-lab")
        .config("spark.sql.shuffle.partitions", str(shuffle_partitions))
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )


def set_mode(spark: SparkSession, *, aqe: bool, broadcast: bool) -> None:
    spark.conf.set("spark.sql.adaptive.enabled", str(aqe).lower())
    spark.conf.set("spark.sql.adaptive.skewJoin.enabled", str(aqe).lower())
    # -1 disables automatic broadcast so the plain join is a sort-merge join.
    spark.conf.set("spark.sql.autoBroadcastJoinThreshold", "10485760" if broadcast else "-1")
    # Small thresholds so AQE can notice skew on laptop-sized data.
    spark.conf.set("spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes", "1048576")
    spark.conf.set("spark.sql.adaptive.advisoryPartitionSizeInBytes", "1048576")


def run(rows: int, shuffle_partitions: int) -> tuple[float, list[Result]]:
    spark = make_spark(shuffle_partitions)
    events = build_events(spark, rows).cache()
    products = build_products(spark).cache()
    share = hot_key_share(events)  # also materializes the cache, so timings exclude data generation

    results: list[Result] = []
    set_mode(spark, aqe=False, broadcast=False)
    results.append(
        timed("1. Baseline (sort-merge join, no AQE)", aggregate(join_plain(events, products)))
    )
    set_mode(spark, aqe=True, broadcast=False)
    results.append(timed("2. AQE skew-join handling", aggregate(join_plain(events, products))))
    set_mode(spark, aqe=False, broadcast=False)
    results.append(timed("3. Salting (16 buckets)", aggregate(join_salted(events, products))))
    set_mode(spark, aqe=False, broadcast=True)
    results.append(timed("4. Broadcast join", aggregate(join_broadcast(events, products))))
    spark.stop()
    return share, results


def to_markdown(rows: int, share: float, results: list[Result]) -> str:
    base = results[0].seconds
    lines = [
        "# Skew lab results (local mode)",
        "",
        f"- Rows: {rows:,}. Hot product_id share measured: {share:.1%}.",
        "- Ran on a laptop, so skew impact is smaller than on a cluster. Check the Spark UI",
        "  (http://localhost:4040 while it runs) for the long task in variant 1.",
        "- Variant 1 includes JVM warm-up. Run the script twice and report the second run.",
        "- Salting can be SLOWER on small data (extra cross join).",
        "  Report what you measure, not what you expect.",
        "",
        "| Variant | Seconds | vs baseline |",
        "|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r.name} | {r.seconds:.2f} | {r.seconds / base:.2f}x |")
    ok = len({(r.groups, r.total_rows) for r in results}) == 1
    lines += ["", f"All variants returned the same groups and row totals: {ok}"]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=5_000_000)
    ap.add_argument("--shuffle-partitions", type=int, default=32)
    ap.add_argument("--out", default="docs/skew_lab_results.md")
    args = ap.parse_args()
    share, results = run(args.rows, args.shuffle_partitions)
    text = to_markdown(args.rows, share, results)
    print(text)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    main()
