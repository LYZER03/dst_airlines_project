"""Deux calendriers UTC indépendants. Aucun accès métier au chargement."""

from datetime import UTC, datetime

from airflow.sdk import dag, get_current_context, task
from airflow.timetables.trigger import CronTriggerTimetable


def build(job: str, hour: int):
    @dag(
        dag_id=f"dst_afklm_{job}",
        schedule=CronTriggerTimetable(f"0 {hour} * * *", timezone="UTC"),
        start_date=datetime(2026, 12, 24, tzinfo=UTC),
        catchup=False,
        max_active_runs=1,
        is_paused_upon_creation=True,
        tags=["dst", "afklm"],
    )
    def pipeline():
        @task(task_id=job, retries=0)
        def process():
            from infra.airflow.afklm_runner import run

            end = get_current_context().get("data_interval_end")
            if end is None:
                raise ValueError("Exécution sans intervalle daté")
            run(job, end)

        process()

    return pipeline()


daily = build("daily", 2)
backfill = build("backfill", 3)
