"""Orchestration manuelle Gold sur copies isolées."""

from datetime import UTC, datetime

from airflow.sdk import dag, task


@dag(
    dag_id="dst_gold_cdg",
    schedule=None,
    start_date=datetime(2026, 12, 28, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    tags=["dst", "gold", "test"],
)
def gold_cdg():
    @task(task_id="verify_reference_and_build_gold", retries=0)
    def process():
        from infra.airflow.runners.gold_runner import run

        run()

    process()


gold = gold_cdg()
