-- =====================================================================
-- Secondary indexes built AFTER the bulk load (sorted index build).
--
-- Base indexes: every foreign key column needs an index whose leftmost
-- column is the FK column (InnoDB would otherwise create one implicitly),
-- so we create them explicitly and pick column orders that also serve the
-- workload. Experiment-only candidate indexes are created by
-- experiments/indexes.py and toggled VISIBLE / INVISIBLE per experiment.
-- =====================================================================
USE flightwx;

-- flight: natural key (carrier + flight number + date + segment). Origin
-- alone is not enough: BTS has one pair of cancelled F9 3237 flights from JFK
-- on 2026-01-04 with the same time but different destinations.
-- Leftmost column carrier_code also supports FK fk_flight_carrier.
ALTER TABLE flight
  ADD UNIQUE KEY uq_flight_natural (carrier_code, flight_number, flight_date, origin_id, dest_id),
  ADD INDEX ix_flight_origin_date (origin_id, flight_date),          -- FK origin; Q1, Q4
  ADD INDEX ix_flight_dest (dest_id),                                -- FK dest
  ADD INDEX ix_flight_tail_date_dep (tail_number, flight_date, sched_dep_utc), -- FK tail; Q6 order
  ADD INDEX ix_flight_cancel_code (cancellation_code);               -- FK cancellation reason

ALTER TABLE aircraft ADD INDEX ix_aircraft_model (model_code);       -- FK model
