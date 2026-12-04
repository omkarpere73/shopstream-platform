# Local Airflow (ticket #65)

Local Airflow is for developing DAGs cheaply. Composer is only for integration tests and demos
(ADR 005). Nothing here touches Google Cloud, so it costs INR 0.

## Versions

| | Local | Composer default build |
|---|---|---|
| Airflow | 2.11.1 | 2.11.1 |
| Python | 3.12.12 | 3.11.8 |

Composer value read from the official Composer version list on 2026-12-04. The Python gap is
real: the code targets 3.11, and the integration run on Composer is the final check.

## What differs from the official compose file

Based on the official 2.11.1 quick-start file. Changes: LocalExecutor, no Redis, Celery worker,
Flower or triggerer; examples off; webserver bound to 127.0.0.1; ../batch mounted read-only
with PYTHONPATH set; ./data mounted; no restart policy. The database password in the file is a
throwaway value for the local container only.

## Run

Start (from the airflow folder):

    cd airflow
    docker compose up airflow-init
    docker compose up -d

Open http://localhost:8080 (login airflow / airflow, local only).

Run one task once, writing under airflow/data/fx/ (git-ignored):

    docker compose exec airflow-scheduler airflow tasks test fx_rates_daily fetch_and_validate 2026-12-02

Run the DAG tests inside the container (the official image has no pytest, so it is installed
for this one run):

    docker compose --profile debug run --rm -v "$PWD/tests:/opt/airflow/tests:ro" \
      -e _PIP_ADDITIONAL_REQUIREMENTS=pytest airflow-cli \
      bash -c "python -m pytest /opt/airflow/tests -q -p no:cacheprovider"

## Stop and clean up

    docker compose down            # stop, keep the database
    docker compose down --volumes  # stop and delete the database

## Observed on 2026-12-03 and 2026-12-04

- The Frankfurter rate for 2026-12-02 changed once between two fetches about 17 hours apart
  (INR 92.6 to 92.63, EUR 0.91865 to 0.91881). The cause is not verified. Three repeat fetches
  afterwards were identical. To be recorded in the FX data contract.
- `import airflow` succeeds on a machine without Airflow, because the repo's own airflow/
  folder is importable as a namespace package. Check airflow.models instead.
