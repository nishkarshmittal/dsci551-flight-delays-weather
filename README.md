# Flight Delays and Weather

**A MySQL physical-design study of every US domestic flight from August 2025 to July 2026**

DSCI 551 Foundations of Data Management · Fall 2026 · Solo project by Nishkarsh Mittal

![MySQL 8.0](https://img.shields.io/badge/MySQL-8.0-4479A1?logo=mysql&logoColor=white)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)

**Final report:** [report/DSCI551_Final_Report_Flight_Delays_and_Weather.pdf](report/DSCI551_Final_Report_Flight_Delays_and_Weather.pdf)

---

## What this project is

Airlines publish when their flights leave, and weather services publish what the sky was doing, but nobody publishes the two together. This project joins them. It loads 7 million flights from the Bureau of Transportation Statistics into MySQL, links each one to the hourly weather at its departure airport and to the aircraft that flew it, and serves the result through a small Streamlit app.

The real subject is **how the database answers questions**. The flight table is several times larger than MySQL's memory cache, and the data is very uneven: Chicago O'Hare has about 300 times as many departures as Grand Forks. So the same query can take milliseconds or seconds depending on how the data sits on disk and which indexes exist. Eight experiments measure those choices with `EXPLAIN ANALYZE` and real timings.

## At a glance

| | |
|---|---|
| Flights | 7,043,857 (Aug 2025 – Jul 2026, 14 airlines, 359 airports) |
| Weather | 3,162,072 airport-hours (hourly, every airport, UTC) |
| Aircraft | 6,329 tail numbers matched to the FAA registry |
| Database | 9 InnoDB tables, about 12 million rows and 3 GB |
| Workload | 10 application queries + a monthly bulk load |
| Experiments | 8 physical-design studies (E1 – E8) |

## What I found

- **Where rows sit on disk matters more than how many there are.** The same index made a small airport's yearly query over 100× faster than a table scan, and Denver's 3.5× slower, because Denver's 319,000 rows had to be fetched from scattered places on disk.
- **Covering indexes are the fix for big subsets.** When an index holds every column a query needs, MySQL never touches the table: Denver's busiest-hours query went from 4.0 s to 98 ms.
- **An index can stand in for a sort.** Reading an index on delay backwards finds the 20 worst delays of the year in 11 ms instead of 7.8 s.
- **Neither join method always wins.** A nested-loop join is best when few rows match; a hash join is 3× faster when every row joins.
- **The optimizer needs statistics.** Without histograms MySQL guessed that a third of hours have heavy snow (the real figure is 0.02%) and picked a plan 58× slower.
- **Indexes cost writes.** With all 17 candidate indexes, a monthly load took 29 s instead of 4 s, so only the nine that earned their place were kept.

## How it fits together

```mermaid
flowchart LR
    BTS[BTS on-time records<br/>12 monthly ZIPs] --> T
    OM[Open-Meteo<br/>hourly weather API] --> T
    FAA[FAA aircraft registry] --> T
    OA[OurAirports +<br/>airportsdata] --> T
    T[transform/<br/>clean, convert to UTC,<br/>match codes] --> L[load/load_mysql.py<br/>LOAD DATA, then indexes,<br/>foreign keys, 11 checks]
    L --> DB[(MySQL 8.0<br/>flightwx)]
    DB --> Q[sql/queries<br/>Q1 – Q10]
    DB --> E[experiments/<br/>E1 – E8]
    DB --> APP[Streamlit app]
```

## Database design

A star schema around the `flight` table. Flights are numbered in date order, so MySQL stores each day's flights together on disk, which many of the results depend on. Each flight finds its weather through a stored UTC departure hour that matches the weather table's primary key (the dotted link below).

```mermaid
erDiagram
    CARRIER ||--o{ FLIGHT : operates
    AIRPORT ||--o{ FLIGHT : "origin / destination"
    AIRCRAFT |o--o{ FLIGHT : flies
    AIRCRAFT_MODEL |o--o{ AIRCRAFT : "model of"
    CANCELLATION_REASON |o--o{ FLIGHT : explains
    FLIGHT ||--o| FLIGHT_DELAY_CAUSE : "late flights only"
    AIRPORT ||--o{ WEATHER_HOURLY : "observed at"
    WEATHER_CODE |o--o{ WEATHER_HOURLY : classifies
    FLIGHT }o..|| WEATHER_HOURLY : "origin_id + dep_hour_utc"

    FLIGHT {
        int flight_id PK "assigned in date order"
        date flight_date
        char carrier_code FK
        int origin_id FK
        int dest_id FK
        varchar tail_number FK
        datetime sched_dep_utc
        datetime dep_hour_utc "stored generated column"
        smallint dep_delay
        smallint arr_delay
        boolean cancelled
    }
    WEATHER_HOURLY {
        int airport_id PK
        datetime obs_hour_utc PK
        decimal precipitation_mm
        decimal snowfall_cm
        decimal wind_gusts_kmh
        tinyint weather_code FK
    }
    FLIGHT_DELAY_CAUSE {
        int flight_id PK
        smallint carrier_delay
        smallint weather_delay
        smallint late_aircraft_delay
    }
```

## The query workload

| # | Question it answers | Main operations |
|---|---|---|
| Q1 | Which departures from an airport left late in a date window, worst first? | range selection, join, ORDER BY … LIMIT |
| Q2 | How reliable is an airline, month by month? | selection, GROUP BY |
| Q3 | Which routes have the worst average arrival delay? | GROUP BY + HAVING, join, top-N |
| Q4 | How much later do an airport's flights leave in snow, rain, storms, gusts or fog? | 4-way join on a composite key |
| Q5 | How much more often are flights cancelled in bad weather, nationally? | 7M × 3M row join, aggregation |
| Q6 | In what order did one aircraft fly its legs on a day, and what delay did each inherit? | LAG() window, ORDER BY |
| Q7 | Do older aircraft arrive later or divert more? | 3-way join, COUNT DISTINCT |
| Q8 | What were the longest delays in a week, month or year? | ORDER BY … LIMIT (top-N) |
| Q9 | How many flights leave an airport each hour, and how punctual is each hour? | GROUP BY, covering index |
| Q10 | How are each airline's delay minutes split across causes? | join on the clustered key |

The SQL is in [`sql/queries/`](sql/queries/). The `*_v2.sql` files are rewrites the experiments showed to be faster; the app uses them.

## The experiments

| Id | Query | What is compared |
|---|---|---|
| E1 | Q1 | no index vs single-column vs composite indexes, and column order; busy vs small airport; one day vs a year |
| E2 | Q2 | when MySQL should ignore an index: airlines with 19.7%, 4.3% and 0.5% of flights; covering index |
| E3 | Q5b, Q10 | histograms vs default guesses, a yes/no flag index, and the join order MySQL picks |
| E4 | Q8 | top-N sort vs reading an index backwards; external merge sort as sort memory grows |
| E5 | Q9, Q6 | covering index that also does the grouping; index-provided order with and without a window function |
| E6 | Q4, Q5, Q10 | nested-loop vs hash join on small and large inputs |
| E7 | Q3 | temporary-table vs streaming aggregation; grouping before joining |
| E8 | monthly load | cost of maintaining 0, 5 and 17 indexes; building indexes after loading; random vs ordered keys |

Each variant runs once cold and five times warm (median reported), with `EXPLAIN`, `EXPLAIN ANALYZE`, I/O counters and the optimizer trace saved to [`experiments/results/`](experiments/results/).

## Repository layout

```
config.py                  paths, study window, MySQL connection (reads .env)
workload.py                registry of the ten workload queries
acquisition/               download_bts.py, download_reference.py, fetch_weather.py
transform/                 build_airports.py, build_flights.py, build_aircraft.py,
                           build_weather.py, build_reference.py
load/load_mysql.py         schema -> LOAD DATA -> indexes -> foreign keys -> validation
sql/01_schema.sql          9 tables, keys, CHECK constraints, generated columns
sql/02_indexes.sql         base secondary indexes
sql/03_foreign_keys.sql    foreign keys (added after loading)
sql/04_validate.sql        referential-integrity and data-quality checks
sql/05_production_design.sql  indexes and histograms chosen from the experiments
sql/queries/               Q1-Q10, plus faster rewrites of Q3, Q7 and Q8 (*_v2.sql)
experiments/               index catalogue, test harness, experiment definitions,
                           bulk-load test, results (JSON + CSV)
app/                       Streamlit interface: Home.py and five pages
docs/                      demo runbook and script
report/                    final report (PDF)
```

## Run it yourself

You need Python 3.11+ (developed on 3.14), MySQL 8.0 (developed on 8.0.44) and about 6 GB of free disk.

```powershell
python -m venv .venv
.venv\Scripts\pip install pandas numpy pymysql requests streamlit airportsdata pyarrow altair
copy .env.example .env          # then put your MySQL password in .env

# 1. download (BTS takes about a minute; weather about 2 hours because of the API's hourly limit)
.venv\Scripts\python acquisition\download_bts.py
.venv\Scripts\python acquisition\download_reference.py
.venv\Scripts\python transform\build_airports.py
.venv\Scripts\python acquisition\fetch_weather.py      # resumable; skips airports already saved

# 2. clean and transform
.venv\Scripts\python transform\build_flights.py
.venv\Scripts\python transform\build_aircraft.py
.venv\Scripts\python transform\build_reference.py
.venv\Scripts\python transform\build_weather.py

# 3. load into MySQL (creates database `flightwx`)
.venv\Scripts\python load\load_mysql.py --step all

# 4. run the experiments (at the default 128 MB buffer pool)
.venv\Scripts\python experiments\indexes.py --create
.venv\Scripts\python experiments\run_experiments.py
.venv\Scripts\python experiments\bulk_load.py

# 5. open the app
.venv\Scripts\streamlit run app\Home.py
```

The loader turns on MySQL's `local_infile` only while it loads and restores it afterwards; all server settings are changed with `SET GLOBAL` and are not persisted. Downloaded and cleaned data (`data/`) is not in the repository, because the scripts re-create it.

## Data sources

| Source | Used for |
|---|---|
| [BTS Reporting Carrier On-Time Performance](https://www.transtats.bts.gov/) | flights, delays, cancellations, delay causes |
| [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) | hourly weather per airport, in UTC |
| [FAA Releasable Aircraft Database](https://registry.faa.gov/database/ReleasableAircraft.zip) | tail number to aircraft model and year built |
| [OurAirports](https://ourairports.com/data/) | airport names, coordinates, elevation |
| [airportsdata](https://pypi.org/project/airportsdata/) | time zone of each airport |

Only three fields are read from the FAA registry (registration number, model code and year built); owner names and addresses are never loaded.
