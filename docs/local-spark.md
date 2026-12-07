# Local Spark tests

Why: the cluster image 3.0 ships Spark 4.1.2, Java 21 and Python 3.12 (Dataproc 3.0.x release
table, read 7 Dec 2026). Local Spark tests use the same versions, in their own virtual
environment, so the main .venv stays light and the pure tests stay fast.

One-time setup (macOS, Homebrew):

    brew install openjdk@21
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12 -m venv .venv-spark
    .venv-spark/bin/python -m pip install -r requirements-spark.txt

Run the Spark tests:

    export JAVA_HOME="$(brew --prefix openjdk@21)/libexec/openjdk.jdk/Contents/Home"
    .venv-spark/bin/pytest -q streaming/test_spark_validation.py

Notes:
- Homebrew's own python3.12 failed to build a venv on 7 Dec 2026 (its pyexpat module could
  not load a symbol from macOS libexpat). Cause not verified. The python.org 3.12 build worked.
- In the main .venv, which has no pyspark, these tests are skipped.
- Not yet verified: the Iceberg runtime jar for Spark 4.1 (needed in the Iceberg ticket).
