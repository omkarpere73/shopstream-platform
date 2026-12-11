# Source me (do not run): the environment local Spark needs (docs/local-spark.md, ticket #98).
#   source scripts/spark-env.sh
# Spark's Python workers use PYSPARK_PYTHON; without it they start the system Python and fail
# with PYTHON_VERSION_MISMATCH.
export JAVA_HOME="$(brew --prefix openjdk@21)/libexec/openjdk.jdk/Contents/Home"
export PYSPARK_PYTHON="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/.venv-spark/bin/python"
