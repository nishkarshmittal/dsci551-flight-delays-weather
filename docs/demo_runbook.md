# Demo runbook (about 8 minutes)

Before class: MySQL80 service running, then in the project folder
`.venv\Scripts\streamlit run app\Home.py` (opens http://localhost:8501).
Run each step once beforehand so the first run is not cold during the demo.

| # | Guideline item | Where | What to show and say |
|---|---|---|---|
| 1 | A. Data acquisition | Data Pipeline page | Pipeline table: BTS ZIPs → Open-Meteo (paced: 21 weighted calls per airport, 5,000/hour limit) → FAA registry. Data-cleaning catches: PBI listed as `DJT` in OurAirports (matched via FAA LID/ICAO); 1 completed flight without arrival data quarantined; one duplicate natural key (F9 3237) → key widened to include destination; helicopters returned by FAA for re-issued N-numbers → airliner check. Monthly loads: ~600k rows in ~3.5 s each. |
| 2 | B. Database | Home page | 9 tables, row counts, ~3+ GB on disk. Relationships: flight → airport (×2), carrier, aircraft → aircraft_model, cancellation_reason; flight_delay_cause 1:0..1; weather join on (origin_id, dep_hour_utc), a stored generated column. flight_id assigned in date order → clustered PK is date-ordered. |
| 3 | C. Query workload | Query Workload page | Q1 (DEN departures > 30 min late on 2026-01-15), Q4 (DEN delay by weather condition), Q2 (Southwest monthly on-time %). State the question first, then run. |
| 4 | D. Physical-design experiment | Plan Lab | Q1 with DEN, 1 day: design "no secondary index" → table scan of 7.0M rows (~3 s, thousands of pages from disk); then custom design with only `ix_flight_origin_date` → range scan, a few hundred rows, ~ms. Then Experiment Results → E1 chart: (date, origin) vs (origin, date) column order for 12 months. |
| 5 | E. Query processing | Experiment Results → E4 / E4b / E6 | Top-N: priority-queue filesort vs backward scan of INDEX(dep_delay); deep pagination: merge passes fall as sort_buffer_size grows (external → internal sort). Joins: index nested loop (eq_ref on weather PK) vs hash join with spill to disk. Window function: MySQL still sorts for LAG() even when the index supplies the order. |
| 6 | F. NoSQL | — | Not applicable: solo project; the proposal replaced the optional NoSQL part with deeper MySQL analysis (E1–E8). |
| 7 | G. Understanding | — | Be ready for: why the optimizer ignores INDEX(carrier_code) for WN (19.7% of rows); why invisible indexes are still maintained on writes (E8); why weather is keyed by (airport_id, obs_hour_utc). |
