# Airflow setup for the books pipeline

## Clean Docker setup

This repository now includes a small, single-container Airflow setup for local development in `docker-compose.yaml`. It uses Airflow Standalone with a persistent metadata file, and keeps the project data on the mounted project directory. It is intended for a laptop or class project; the computer and Docker must stay running for the daily schedule to fire.

From this repository directory in Ubuntu/WSL:

1. Copy `.env.example` to `.env` and set your SQL Server password locally. Generate a Fernet key with `openssl rand -base64 32 | tr '/+' '_-'` and paste the output as `FERNET_KEY` in `.env`. Keep `.env` private; it is excluded from Git.
2. Build and start the clean Airflow container with `docker compose up -d --build`.
3. Read the generated Standalone login from `docker compose logs airflow`, then open `http://localhost:8081`. Enable/verify the `books_web_to_sql_server` DAG and trigger it once to verify the connection.

The container maps `host.docker.internal` to the Docker host gateway. If SQL Server is on the Windows host and the first task cannot connect, check SQL Server TCP/IP and firewall access on port 1433, then try the Windows host's reachable IP in `DB_SERVER`.

The DAG `books_web_to_sql_server` runs the simulator, processor, and SQL Server loader once per day. The simulator starts from the latest earlier raw JSON snapshot and writes a changed snapshot for that Airflow logical date. This makes each day’s changes reproducible without depending on a live source site. The scraper remains available for manually refreshing the seed data when you find a suitable source.

## 1. Mount the project into Airflow

The Airflow scheduler and the worker that runs tasks must both see this repository at the same path. For a Docker-based Airflow install, mount the repository at `/opt/airflow/project` and mount its `dags` directory at `/opt/airflow/dags`. Set `PROJECT_DIR=/opt/airflow/project` in the Airflow environment.

Install the packages from `requirements.txt` in the Airflow task environment. On Ubuntu/Debian-based Airflow images, `pyodbc` also needs `unixodbc`, `unixodbc-dev`, and Microsoft's Microsoft ODBC Driver 18 for SQL Server. The Microsoft package repository setup depends on the Ubuntu release and should be added to the Airflow image (not installed only in a temporary task container).

## 2. Configure SQL Server connectivity

Set these environment variables on the Airflow task runner (and scheduler if it also runs tasks):

```text
DB_SERVER=host.docker.internal,1433
DB_NAME=products_db
DB_USER=airflow_user
DB_PASSWORD=<your SQL Server password>
DB_DRIVER=ODBC Driver 18 for SQL Server
```

The SQL Server host you provided is `LAPTOP-3VA9D0AE` on port `1433`. When Airflow runs in Docker on that Windows host, try `host.docker.internal,1433`; if it does not resolve from the task container, use the Windows host's reachable IP and port instead. SQL Server must have TCP/IP enabled, listen on that port, allow remote connections, and have SQL Server Authentication enabled. The `airflow_user` login needs read/write access to `products_db`. Add these values under the `environment:` section of the Airflow task-running service in the Compose file that starts your Airflow containers. Keep the real password in a local `.env` or Docker secret and out of Git and DAG source.

For example, in the Airflow service that executes Bash tasks, add:

```yaml
env_file:
  - .env
environment:
  PROJECT_DIR: /opt/airflow/project
  DB_SERVER: ${DB_SERVER}
  DB_NAME: ${DB_NAME}
  DB_USER: ${DB_USER}
  DB_PASSWORD: ${DB_PASSWORD}
  DB_DRIVER: ${DB_DRIVER}
```

Put the connection values in a local `.env` beside that Compose file. The repository's `.env.example` is a template; copy it and replace the password locally. Make sure the same service has the project and DAG volume mounts described above.

## 3. Start and run

Restart Airflow after adding the DAG and dependencies, then make sure `books_web_to_sql_server` is unpaused in the Airflow UI. Trigger it once manually to confirm connectivity, then leave the scheduler container running. The DAG runs automatically every day at midnight in `Africa/Cairo`; `catchup=False` prevents it from creating historical runs. The repository already contains a seed JSON file under `data/raw`, so the first simulation can use it. Keep `data` mounted persistently into the Airflow task environment so each day's snapshot is available to the next run.

The schema script now checks whether `products_db` exists before creating it. Since you already created the database and tables, there is no need to rerun the schema just to use this DAG.
