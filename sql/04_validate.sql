-- =====================================================================
-- Post-load validation. Every query returns (check_name, violations);
-- all violation counts must be 0. Run by load/load_mysql.py.
-- =====================================================================
USE flightwx;

SELECT 'flight.carrier_code -> carrier' AS check_name, COUNT(*) AS violations
FROM flight f LEFT JOIN carrier c ON c.carrier_code = f.carrier_code WHERE c.carrier_code IS NULL
UNION ALL
SELECT 'flight.origin_id -> airport', COUNT(*)
FROM flight f LEFT JOIN airport a ON a.airport_id = f.origin_id WHERE a.airport_id IS NULL
UNION ALL
SELECT 'flight.dest_id -> airport', COUNT(*)
FROM flight f LEFT JOIN airport a ON a.airport_id = f.dest_id WHERE a.airport_id IS NULL
UNION ALL
SELECT 'flight.tail_number -> aircraft', COUNT(*)
FROM flight f LEFT JOIN aircraft a ON a.tail_number = f.tail_number
WHERE f.tail_number IS NOT NULL AND a.tail_number IS NULL
UNION ALL
SELECT 'flight.cancellation_code -> cancellation_reason', COUNT(*)
FROM flight f LEFT JOIN cancellation_reason r ON r.code = f.cancellation_code
WHERE f.cancellation_code IS NOT NULL AND r.code IS NULL
UNION ALL
SELECT 'flight_delay_cause.flight_id -> flight', COUNT(*)
FROM flight_delay_cause d LEFT JOIN flight f ON f.flight_id = d.flight_id WHERE f.flight_id IS NULL
UNION ALL
SELECT 'aircraft.model_code -> aircraft_model', COUNT(*)
FROM aircraft a LEFT JOIN aircraft_model m ON m.model_code = a.model_code
WHERE a.model_code IS NOT NULL AND m.model_code IS NULL
UNION ALL
SELECT 'weather_hourly.airport_id -> airport', COUNT(*)
FROM weather_hourly w LEFT JOIN airport a ON a.airport_id = w.airport_id WHERE a.airport_id IS NULL
UNION ALL
SELECT 'weather_hourly.weather_code -> weather_code', COUNT(*)
FROM weather_hourly w LEFT JOIN weather_code c ON c.code = w.weather_code
WHERE w.weather_code IS NOT NULL AND c.code IS NULL
UNION ALL
SELECT 'flights without a weather hour at origin', COUNT(*)
FROM flight f LEFT JOIN weather_hourly w ON w.airport_id = f.origin_id AND w.obs_hour_utc = f.dep_hour_utc
WHERE w.airport_id IS NULL
UNION ALL
SELECT 'delay-cause rows for flights not 15+ min late', COUNT(*)
FROM flight_delay_cause d JOIN flight f ON f.flight_id = d.flight_id
WHERE NOT (f.arr_delay >= 15 OR f.diverted = 1);
