"""Rattrapage météo CDG, indépendant du calendrier des vols."""

from datetime import UTC, datetime

from airflow.sdk import dag, get_current_context, task
from airflow.timetables.trigger import CronTriggerTimetable


@dag(
    dag_id="dst_weather_cdg",
    schedule=CronTriggerTimetable("0 4 * * *", timezone="UTC"),
    start_date=datetime(2026, 12, 28, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    tags=["dst", "weather", "cdg"],
)
def weather_cdg():
    @task(task_id="backfill_weather", retries=0)
    def process():
        from infra.airflow.runners.collection import interval_end
        from infra.airflow.runners.weather_runner import run

        run(interval_end(get_current_context()))

    process()


weather = weather_cdg()
