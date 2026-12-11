-- Q4 Weather impact at an airport
-- How much later do departures from airport X leave when the weather at the
-- scheduled departure hour is snowy, stormy, wet, gusty or foggy?
-- (4-way join: flight -> airport, flight -> weather_hourly on the composite
-- key (airport, UTC hour), weather_hourly -> weather_code; GROUP BY a CASE)
SELECT CASE
         WHEN wc.category IN ('snow', 'freezing')  THEN 'snow / freezing precip'
         WHEN wc.category = 'thunderstorm'         THEN 'thunderstorm'
         WHEN wc.category IN ('rain', 'drizzle')   THEN 'rain / drizzle'
         WHEN w.wind_gusts_kmh >= 50               THEN 'strong gusts (50+ km/h)'
         WHEN wc.category = 'fog'                  THEN 'fog'
         ELSE 'no significant weather'
       END                                    AS conditions,
       COUNT(*)                               AS departures,
       ROUND(AVG(f.dep_delay), 1)             AS avg_dep_delay,
       ROUND(100 * AVG(f.dep_delay >= 15), 1) AS pct_delayed_15
FROM flight f
JOIN airport o         ON o.airport_id = f.origin_id
JOIN weather_hourly w  ON w.airport_id = f.origin_id AND w.obs_hour_utc = f.dep_hour_utc
JOIN weather_code wc   ON wc.code = w.weather_code
WHERE o.iata_code = %(airport)s
  AND f.flight_date BETWEEN %(date_from)s AND %(date_to)s
  AND f.cancelled = 0
GROUP BY conditions
ORDER BY avg_dep_delay DESC
