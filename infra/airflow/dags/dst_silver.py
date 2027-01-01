"""Transformation manuelle de la copie Bronze 2026."""

from datetime import UTC, datetime

from airflow.sdk import dag, task


@dag(
    dag_id="dst_silver_cdg",
    schedule=None,
    start_date=datetime(2026, 12, 28, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    tags=["dst", "silver", "test"],
)
def silver_cdg():
    @task(task_id="prepare_validate_export", retries=0)
    def process():
        from infra.airflow.runners.silver_runner import run

        run()

    process()


silver = silver_cdg()
