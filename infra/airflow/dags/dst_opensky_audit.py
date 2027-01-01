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
        from infra.airflow.runners.collection import interval_end
        from infra.airflow.runners.opensky_runner import run

        run(interval_end(get_current_context()))

    check()


opensky_audit = audit_lfpg()
