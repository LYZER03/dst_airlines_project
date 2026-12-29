"""Contrôle LFPG indépendant du collecteur Windows."""

from datetime import UTC, datetime

from airflow.sdk import dag, get_current_context, task
from airflow.timetables.trigger import CronTriggerTimetable


@dag(
    dag_id="dst_opensky_audit",
    schedule=CronTriggerTimetable("0 10 * * *", timezone="UTC"),
    start_date=datetime(2026, 12, 28, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    tags=["dst", "opensky", "audit"],
)
def audit_lfpg():
    @task(task_id="check_lfpg", retries=0)
    def check():
        from infra.airflow.opensky_runner import run

        end = get_current_context().get("data_interval_end")
        if end is None:
            raise ValueError("Intervalle Airflow obligatoire")
        run(end)

    check()


opensky_audit = audit_lfpg()
