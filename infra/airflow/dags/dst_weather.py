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
        from infra.airflow.weather_runner import run

        end = get_current_context().get("data_interval_end")
        if end is None:
            raise ValueError("Exécution sans intervalle daté")
        run(end)

    process()


weather = weather_cdg()
