# Flight Delays and Weather — a MySQL physical-design study

DSCI 551 (Foundations of Data Management), Fall 2026 course project. Solo project.

Every reported US domestic flight from **August 2025 to July 2026** (7,043,857 rows, BTS) is linked
to the **hourly weather at its departure airport** (Open-Meteo) and to the **aircraft** that flew it
(FAA registry) in MySQL 8.0. The workload of ten application queries plus a monthly bulk load is
then used to study how physical design (B+ tree indexes, column order, covering indexes,
histograms, sort and join buffers) changes the plans MySQL chooses and the time they take.

The final report is [report/DSCI551_Final_Report_Flight_Delays_and_Weather.pdf](report/DSCI551_Final_Report_Flight_Delays_and_Weather.pdf).

## Repository layout

```
config.py                  paths, study window, MySQL connection (reads .env)
workload.py                registry of the ten workload queries (question, parameters, operations)
acquisition/               download_bts.py, download_reference.py, fetch_weather.py
transform/                 build_airports.py, build_flights.py, build_aircraft.py,
                           build_weather.py, build_reference.py
load/load_mysql.py         schema -> LOAD DATA -> indexes -> foreign keys -> validation
sql/01_schema.sql          9 tables, keys, CHECK constraints, generated columns
sql/02_indexes.sql         base secondary indexes (natural key + foreign-key indexes)
sql/03_foreign_keys.sql    foreign keys (added after loading)
sql/04_validate.sql        referential-integrity and data-quality checks
sql/05_production_design.sql  workload indexes + histograms chosen from the experiments
sql/queries/q01..q10.sql   the query workload (named parameters, %(name)s)
sql/queries/*_v2.sql       rewrites of Q3, Q7, Q8 that the experiments showed to be faster
                           (the app uses them; the originals are kept for comparison)
experiments/indexes.py     candidate-index catalogue, visibility toggling, production design
experiments/harness.py     runs a query under alternative designs; EXPLAIN / ANALYZE / timings / counters
experiments/definitions.py experiment designs x workload conditions (E1-E7b)
experiments/bulk_load.py   E8: monthly bulk load under alternative index designs
experiments/report_tables.py  markdown tables / details from the result files
experiments/results/       JSON per experiment, summary.csv, load and index-build timings
docs/demo_runbook.md       what to show in the in-class demo, in order
app/                       Streamlit interface: Home.py (navigation), views/ (5 pages), ui.py, db.py
.streamlit/config.toml     app theme
data/                      raw downloads and cleaned load files (git-ignored, re-creatable)
```

## Reproducing everything

Requirements: Windows/macOS/Linux, Python 3.11+ (developed on 3.14), MySQL 8.0 (developed on 8.0.44),
~6 GB free disk.

```powershell
python -m venv .venv
.venv\Scripts\pip install pandas numpy pymysql requests streamlit airportsdata pyarrow altair
copy .env.example .env          # then put your MySQL password in .env

# 1. acquire (BTS ~1 min; weather ~2 h because of the Open-Meteo hourly limit)
.venv\Scripts\python acquisition\download_bts.py
.venv\Scripts\python acquisition\download_reference.py
.venv\Scripts\python transform\build_airports.py
.venv\Scripts\python acquisition\fetch_weather.py      # resumable; skips airports already saved

# 2. transform
.venv\Scripts\python transform\build_flights.py
.venv\Scripts\python transform\build_aircraft.py
.venv\Scripts\python transform\build_reference.py
.venv\Scripts\python transform\build_weather.py

# 3. load (creates database `flightwx`; raises the buffer pool to 3 GB only while loading)
.venv\Scripts\python load\load_mysql.py --step all

# 4. experiments (run at the default 128 MB buffer pool)
.venv\Scripts\python experiments\indexes.py --create
.venv\Scripts\python experiments\run_experiments.py
.venv\Scripts\python experiments\bulk_load.py

# 5. interface
.venv\Scripts\streamlit run app\Home.py
```

The loader needs `local_infile`; it switches the server setting on for the duration of the load and
restores it afterwards. All server-setting changes are `SET GLOBAL` (not persisted).

## Experiments

| Id | Query | What is compared |
|---|---|---|
| E1 | Q1 departure board | no index vs (origin), (date), (origin, date), (date, origin); hub vs small airport; 1 day vs 12 months |
| E2 | Q2 carrier scorecard | no index vs (carrier) vs forced (carrier) vs covering index; carriers with 19.7% / 4.3% / 0.5% of rows |
| E3 | Q5b, Q10 | histograms and a boolean-flag index vs default cardinality guesses; join order |
| E4 / E4c | Q8 top-N | top-N filesort vs backward index scan; LIMIT above a join vs in a derived table |
| E4b | Q8 page 10,001 | external merge sort vs sort_buffer_size; index order for deep pagination |
| E5 / E5b | Q9, Q6 | covering index and index-ordered GROUP BY; index-provided order with and without a window function |
| E6 | Q4, Q5, Q7, Q10 | index nested-loop vs hash join (256 KB vs 1 GB join buffer); aggregate-before-join rewrite |
| E7 / E7b | Q3 worst routes | temporary-table vs streaming aggregation; aggregate-before-join rewrite |
| E8 | monthly load | PK only vs 5 vs 17 secondary indexes; build-after-load; random primary-key order |

Each query variant: one cold run + five warm runs (median reported), EXPLAIN / FORMAT=TREE /
EXPLAIN ANALYZE, handler and InnoDB I/O counters, optimizer-trace filesort summary.

## Data sources

| Source | Access | Used for |
|---|---|---|
| BTS Reporting Carrier On-Time Performance (1987–present) | monthly ZIPs, `transtats.bts.gov/PREZIP/` | flights, delays, cancellations, delay causes |
| Open-Meteo Historical Weather API | `archive-api.open-meteo.com/v1/archive`, 10,000 calls/day, 5,000/hour, 600/min (weighted) | hourly weather per airport, UTC |
| FAA Releasable Aircraft Database | `registry.faa.gov/database/ReleasableAircraft.zip` | tail number → model, year built |
| OurAirports | `davidmegginson.github.io/ourairports-data/airports.csv` | airport names, coordinates, elevation |
| airportsdata (PyPI) | package data | IANA time zone per airport |

Only three FAA registry fields are used (N-number, model code, year of manufacture); registrant names
and addresses are never loaded.
