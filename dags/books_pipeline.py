import os
import pendulum
from airflow import DAG
from airflow.providers.standard.operators.bash import BashOperator


PROJECT_DIR = os.getenv("PROJECT_DIR", "/opt/airflow/project")
PYTHON = os.getenv("PIPELINE_PYTHON", "python")

with DAG(
    dag_id="books_web_to_sql_server",
    description="Simulate daily book changes, clean the snapshot, and load SQL Server",
    start_date=pendulum.datetime(2026, 12, 1, tz="Africa/Cairo"),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    tags=["books", "etl"],
) as dag:
    simulate = BashOperator(
        task_id="simulate_daily_changes",
        bash_command=(
            f'cd "{PROJECT_DIR}" && {PYTHON} src/simulator/simulate_changes.py '
            f'--date "{{{{ ds }}}}" --overwrite'
        ),
    )

    process = BashOperator(
        task_id="clean_data",
        bash_command=(
            f'cd "{PROJECT_DIR}" && {PYTHON} src/processing/processor.py '
            f'"{PROJECT_DIR}/data/raw/books_raw_{{{{ ds }}}}.csv"'
        ),
    )

    load = BashOperator(
        task_id="load_sql_server",
        bash_command=(
            f'cd "{PROJECT_DIR}" && {PYTHON} src/loader/loader.py '
            f'"{PROJECT_DIR}/data/processed/books_clean_{{{{ ds }}}}.csv"'
        ),
    )

    simulate >> process >> load
