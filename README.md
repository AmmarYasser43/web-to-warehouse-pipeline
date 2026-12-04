[README.md](https://github.com/user-attachments/files/35876158/README.md)
# Web-to-Warehouse Pipeline

A small ETL project for book data. Every day it generates a new snapshot of a bookstore catalog, cleans it, loads it into SQL Server, and makes it available to Power BI. Airflow (running in Docker) handles the scheduling.

We built it as a data engineering project, so the goal was to practice the full path from raw data to a dashboard, not to scrape anything at scale.

## Why a simulator?

We started with [Books to Scrape](https://books.toscrape.com/), a practice site made for scraping. The problem is that it never changes. Prices stay the same, no books appear or disappear, so there is nothing interesting to track over time.

To get around that, we scraped the site once and kept the result as our starting data. After that, a simulator creates a new "day" on top of the previous one by:

- changing some prices (up or down by up to 20%)
- removing some books and adding new ones
- moving a few books to a different category
- marking a few books as out of stock

Just to be clear: these changes are made up. The simulator exists to show how the pipeline handles change. It is not real data from the website.

## How it works

```mermaid
flowchart LR
    A[Starting data<br/>data/raw JSON] --> B[Daily simulator]
    B --> C[New snapshot<br/>JSON + CSV]
    B --> D[Change log<br/>sim_changes JSON]
    C --> E[Processor<br/>cleaning]
    E --> F[Clean CSV<br/>data/processed]
    F --> G[Loader]
    G --> H[(SQL Server)]
    H --> I[Power BI]
    J[Airflow DAG] -. schedules .-> B
    J -.-> E
    J -.-> G
```

The three steps always run in order. Cleaning waits for the simulator, and loading waits for cleaning.

## Project layout

```text
dags/books_pipeline.py            Airflow DAG
src/scraper/scraper.py            one-off scraper for the starting data
src/simulator/simulate_changes.py daily change generator
src/processing/processor.py       cleaning
src/loader/loader.py              SQL Server loader
database/Schema/schema.sql        database, tables, indexes
data/raw/                         raw snapshots and change logs
data/processed/                   cleaned CSVs
power bi/                         Power BI template (.pbix)
docker-compose.yaml
Dockerfile.airflow
requirements.txt
.env.example
AIRFLOW.md                        extra notes on the Airflow setup
```

## The pieces

**Scraper.** Pulls every book from Books to Scrape, category by category. It waits between requests, retries on failures, and saves after each category so you can stop and resume. We only run it by hand when we want to refresh the starting data. It is not part of the daily schedule.

**Simulator.** Takes the latest snapshot older than the run date and writes a new one dated with Airflow's run date. It also writes a `sim_changes_<date>.json` file listing exactly what it changed, which is handy for checking that the SQL results are correct. It uses a fixed random seed, so the same inputs always give the same changes.

**Processor.** Cleans the raw CSV (details below) and saves `books_clean_<date>.csv`.

**Loader.** Writes the clean file to SQL Server inside a single transaction. If anything fails, everything is rolled back.

### Simulator options

```bash
python simulate_changes.py                      # latest snapshot, one day later
python simulate_changes.py --days 7 --seed 7
python simulate_changes.py --removed 30 --new 30
python simulate_changes.py --date 2026-10-25 --overwrite
```

| Flag | Default | What it does |
|---|---|---|
| `--days` | 1 | days after the input snapshot |
| `--seed` | 42 | random seed |
| `--removed` / `--new` | 20 / 20 | books removed / added |
| `--category` | 15 | category changes |
| `--stock` | 10 | books going out of stock |
| `--price-pct` | 0.10 | share of books with a new price |
| `--date` | none | exact output date (Airflow uses this) |
| `--overwrite` | off | replace an existing snapshot |

## What the cleaning step does

- drops rows with no title, price, or URL
- trims extra spaces in titles and categories
- turns prices like `£51.77` into numbers
- turns ratings like `Four` into 4
- turns the availability text into a true/false `In_stock`
- converts the scrape time to UTC
- rejects negative prices
- removes duplicate URLs and keeps the last one

We only report duplicate titles and don't delete them, because two different books can have the same title.

## Database

Three tables:

```mermaid
erDiagram
    categories ||--o{ products : classifies
    categories ||--o{ price_history : "category at snapshot"
    products ||--o{ price_history : "has snapshots"

    categories {
        int category_id PK
        nvarchar name UK
    }
    products {
        int product_id PK
        nvarchar url UK
        nvarchar title
        int category_id FK
        date first_seen_date
        date last_seen_date
        bit is_active
    }
    price_history {
        int product_id PK, FK
        date snapshot_date PK
        decimal price
        tinyint rating
        bit in_stock
        int category_id FK
        datetimeoffset scraped_at
    }
```

- `categories` is a simple lookup table.
- `products` has one row per book and holds its current state.
- `price_history` has one row per book per day, so it keeps growing. It stores the category too, so we can spot books that changed category.

When the loader runs, it adds new categories, inserts new books, and updates existing ones. Any book that was active before but is missing from today's snapshot gets `is_active = 0`. Then it adds today's history rows. If you load the same file twice, the second run skips rows that already exist, so nothing gets duplicated.

Because of that, `products` stays roughly the same size, while `price_history` grows by about one snapshot per day.

## Airflow

The DAG is called `books_web_to_sql_server` and has three tasks:

```mermaid
flowchart LR
    S[simulate_daily_changes] --> C[clean_data] --> L[load_sql_server]
```

It runs daily at midnight (Africa/Cairo time). `catchup` is off so Airflow doesn't try to create runs for past days, and `max_active_runs` is 1 so two runs never overlap.

## Running it

You'll need Docker, a SQL Server instance with TCP/IP enabled on port 1433 and SQL authentication turned on, and Power BI Desktop if you want the report.

1. Run `database/Schema/schema.sql` once to create the database and tables.
2. Copy `.env.example` to `.env`, then fill in your values:

   ```text
   FERNET_KEY=<generate with: openssl rand -base64 32 | tr '/+' '_-'>
   DB_SERVER=host.docker.internal,1433
   DB_NAME=products_db
   DB_USER=airflow_user
   DB_PASSWORD=<your password>
   DB_DRIVER=ODBC Driver 18 for SQL Server
   ```

3. Start everything:

   ```bash
   docker compose up -d --build
   docker compose logs airflow
   ```

4. Find the generated login in the logs, open http://localhost:8081, unpause the DAG, and trigger it once to check the connection.

Keep `.env` out of Git. It has your password in it.

This is a local setup meant for a laptop. Airflow runs in standalone mode with SQLite, so your computer and Docker have to be on when the schedule fires.

## Power BI

Open `power bi/power BI bookstore.pbix` in Power BI Desktop and point it to your SQL Server and the `products_db` database. It uses Import mode, so hit Refresh after new data is loaded. If you publish it to Power BI Service later, you'll need an on-premises data gateway to reach a local SQL Server.

The relationships are `categories.category_id` to `products.category_id`, and `products.product_id` to `price_history.product_id`. Most of the interesting visuals (price over time, product counts per day) come from `price_history`.

## Things that went wrong along the way

Some problems we ran into, in case you hit them too:

- **Can't connect to SQL Server from Docker.** Check that TCP/IP and the firewall allow port 1433. If `host.docker.internal` doesn't work, use the Windows host's IP.
- **Login failed.** We had left the default password in `.env` once. Make sure it matches the real SQL account.
- **Dependency conflicts.** Pinning `pandas` clashed with Airflow's own constraints, so `requirements.txt` is left unpinned.
- **DAG disappeared from the UI after a reboot.** `airflow dags list` still showed it. Restarting the container fixed it.
- **"Snapshot already exists".** Use `--overwrite` or delete that day's files.
- **Windows authentication.** The loader used to rely on it and a hard-coded machine name. We switched to environment variables because Airflow runs on Linux inside Docker.
