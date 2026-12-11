-- =====================================================================
-- Production physical design, chosen from the experiments (report, section E).
-- Run after 02_indexes.sql / 03_foreign_keys.sql on a freshly loaded database.
-- (experiments/indexes.py --production reaches the same state on the
-- experiment database by toggling visibility; for production the rejected
-- candidates should be DROPPED, because invisible indexes are still
-- maintained on every insert - experiment E8.)
-- =====================================================================
USE flightwx;

-- Workload indexes adopted on top of the five base (key / foreign-key) indexes
ALTER TABLE flight
  ADD INDEX ix_carrier_cover     (carrier_code, flight_date, arr_delay, cancelled),     -- Q2 (E2), narrow scan for Q10
  ADD INDEX ix_origin_hour_cover (origin_id, sched_dep_hour, dep_delay, cancelled),     -- Q9 (E5)
  ADD INDEX ix_dep_delay         (dep_delay),                                           -- Q8 top-N (E4)
  ADD INDEX ix_origin_dephour    (origin_id, dep_hour_utc);                             -- weather-driven joins (E3)

-- Optimizer statistics: histograms on non-indexed predicate columns (E3)
ANALYZE TABLE flight UPDATE HISTOGRAM ON flight_date WITH 256 BUCKETS;
ANALYZE TABLE flight UPDATE HISTOGRAM ON cancelled WITH 2 BUCKETS;
ANALYZE TABLE weather_hourly UPDATE HISTOGRAM ON snowfall_cm WITH 128 BUCKETS;
