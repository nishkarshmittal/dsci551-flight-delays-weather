-- Q5 Weather and cancellations (national)
-- Across all airports, how much more often are flights cancelled when it is
-- snowing or raining at the origin in the scheduled hour than when it is dry?
-- (large 2-way join flight x weather_hourly, aggregation, GROUP BY a CASE)
SELECT CASE
         WHEN w.snowfall_cm > 0        THEN 'snow'
         WHEN w.precipitation_mm >= 1  THEN 'rain >= 1 mm/h'
         WHEN w.precipitation_mm > 0   THEN 'light rain'
         ELSE 'dry'
       END                                   AS conditions,
       COUNT(*)                              AS flights,
       SUM(f.cancelled)                      AS cancelled,
       ROUND(100 * AVG(f.cancelled), 2)      AS cancel_pct,
       ROUND(100 * AVG(f.cancellation_code = 'B'), 2) AS weather_cancel_pct
FROM flight f
JOIN weather_hourly w ON w.airport_id = f.origin_id AND w.obs_hour_utc = f.dep_hour_utc
WHERE f.flight_date BETWEEN %(date_from)s AND %(date_to)s
GROUP BY conditions
ORDER BY cancel_pct DESC
