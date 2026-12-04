"""Daily FX rates DAG (guide 8.3 and 12.1, ticket #65).

Thin on purpose: no business logic here. All of it lives in batch/fx_pipeline.py and is
tested there. The data folder comes from the FX_DATA_ROOT environment variable.
"""

import logging
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from airflow.decorators import dag, task
from fx_pipeline import run_fx_day

log = logging.getLogger(__name__)


def alert_on_failure(context: dict[str, Any]) -> None:
    """Failure callback. For now it writes one clear log line; real alerts come in Week 7."""
    task_instance = context["task_instance"]
    log.error(
        "ALERT dag=%s task=%s ds=%s try=%s",
        task_instance.dag_id,
        task_instance.task_id,
        context.get("ds"),
        task_instance.try_number,
    )


DEFAULT_ARGS = {
    "owner": "data-platform",
    "retries": 3,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=20),
    "execution_timeout": timedelta(minutes=10),
    "on_failure_callback": alert_on_failure,
}


def data_root() -> Path:
    """Where the FX folders live. Read when a task runs, so DAG parsing stays fast."""
    root = os.environ.get("FX_DATA_ROOT")
    if not root:
        raise RuntimeError("FX_DATA_ROOT is not set")
    return Path(root)


@dag(
    dag_id="fx_rates_daily",
    schedule="0 1 * * *",
    start_date=datetime(2026, 11, 1),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["fx", "batch", "ticket-65"],
)
def fx_rates_daily() -> None:
    @task
    def fetch_and_validate(ds: str | None = None) -> str:
        """Fetch, validate and write one date. A rerun overwrites only that date."""
        if ds is None:
            raise ValueError("ds is missing from the task context")
        return str(run_fx_day(date.fromisoformat(ds), data_root()))

    @task.sensor(poke_interval=30, timeout=300, mode="reschedule")
    def wait_for_file(path: str) -> bool:
        """Stand-in for the GCS object sensor that replaces it in Week 4."""
        return Path(path).exists()

    wait_for_file(fetch_and_validate())


fx_rates_daily()
