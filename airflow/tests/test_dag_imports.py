"""DAG import tests (issue #65).

Skipped when real Airflow is not installed. Note that "airflow" alone is not a safe check:
the repo's own airflow/ folder is importable as a namespace package, so we ask for
airflow.models, which only the real Airflow has.
"""

from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("airflow.models")
from airflow.models import DAG, DagBag  # noqa: E402

DAGS = Path(__file__).resolve().parents[1] / "dags"


def _bag() -> DagBag:
    return DagBag(dag_folder=str(DAGS), include_examples=False)


def _fx_dag() -> DAG:
    dag = _bag().get_dag("fx_rates_daily")
    assert dag is not None
    return dag


def test_no_import_errors() -> None:
    assert _bag().import_errors == {}


def test_fx_dag_has_the_expected_tasks_and_order() -> None:
    dag = _fx_dag()
    assert set(dag.task_ids) == {"fetch_and_validate", "wait_for_file"}
    assert dag.get_task("wait_for_file").upstream_task_ids == {"fetch_and_validate"}


def test_fx_dag_schedule_and_catchup() -> None:
    dag = _fx_dag()
    assert dag.schedule_interval == "0 1 * * *"
    assert dag.catchup is False
    assert dag.max_active_runs == 1


def test_every_task_has_retries_timeout_and_failure_callback() -> None:
    for task in _fx_dag().tasks:
        assert task.retries == 3
        assert task.retry_exponential_backoff is True
        assert task.execution_timeout == timedelta(minutes=10)
        assert task.on_failure_callback is not None
