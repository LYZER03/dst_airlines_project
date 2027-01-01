"""Pipeline ML manuel, sans import des dépendances métier au chargement."""

from datetime import UTC, datetime

from airflow.sdk import dag, get_current_context, task


@dag(
    dag_id="dst_ml_cdg",
    schedule=None,
    start_date=datetime(2026, 12, 28, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    tags=["dst", "ml", "test"],
)
def ml_cdg():
    @task(task_id="run_ml_pipeline", retries=0)
    def process():
        from infra.airflow.runners.ml_runner import run

        context = get_current_context()
        run(context["run_id"], context["ti"].try_number)

    process()


ml = ml_cdg()
