# Skew lab results (local mode)

- Rows: 5,000,000. Hot product_id share measured: 40.0%.
- Ran on a laptop, so skew impact is smaller than on a cluster. Check the Spark UI
  (http://localhost:4040 while it runs) for the long task in variant 1.
- Variant 1 includes JVM warm-up. Run the script twice and report the second run.
- Salting can be SLOWER on small data (extra cross join).
  Report what you measure, not what you expect.

| Variant | Seconds | vs baseline |
|---|---|---|
| 1. Baseline (sort-merge join, no AQE) | 3.60 | 1.00x |
| 2. AQE skew-join handling | 1.38 | 0.38x |
| 3. Salting (16 buckets) | 4.67 | 1.30x |
| 4. Broadcast join | 0.82 | 0.23x |

All variants returned the same groups and row totals: True
