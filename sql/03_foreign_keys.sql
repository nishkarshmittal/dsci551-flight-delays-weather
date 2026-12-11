-- =====================================================================
-- Foreign keys, added after loading with foreign_key_checks = 0 so InnoDB
-- adds them in place (no table rebuild, no 7M-row validation inside the
-- ALTER). Referential integrity is then verified explicitly by
-- sql/04_validate.sql (anti-joins that must all return 0).
-- =====================================================================
USE flightwx;
SET foreign_key_checks = 0;

ALTER TABLE aircraft
  ADD CONSTRAINT fk_aircraft_model FOREIGN KEY (model_code) REFERENCES aircraft_model (model_code);

ALTER TABLE flight
  ADD CONSTRAINT fk_flight_carrier FOREIGN KEY (carrier_code)      REFERENCES carrier (carrier_code),
  ADD CONSTRAINT fk_flight_origin  FOREIGN KEY (origin_id)         REFERENCES airport (airport_id),
  ADD CONSTRAINT fk_flight_dest    FOREIGN KEY (dest_id)           REFERENCES airport (airport_id),
  ADD CONSTRAINT fk_flight_tail    FOREIGN KEY (tail_number)       REFERENCES aircraft (tail_number),
  ADD CONSTRAINT fk_flight_cancel  FOREIGN KEY (cancellation_code) REFERENCES cancellation_reason (code);

ALTER TABLE flight_delay_cause
  ADD CONSTRAINT fk_cause_flight FOREIGN KEY (flight_id) REFERENCES flight (flight_id) ON DELETE CASCADE;

ALTER TABLE weather_hourly
  ADD CONSTRAINT fk_wx_airport FOREIGN KEY (airport_id)   REFERENCES airport (airport_id),
  ADD CONSTRAINT fk_wx_code    FOREIGN KEY (weather_code) REFERENCES weather_code (code);

SET foreign_key_checks = 1;
