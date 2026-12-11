-- Q10 Delay causes by carrier
-- For flights that arrived 15+ minutes late, how are each carrier's delay
-- minutes split between carrier, weather, air-system, security and
-- late-arriving-aircraft causes?
-- (join of the 1:0..1 detail table to the fact table on the clustered key,
-- join to carrier, aggregation, GROUP BY, ORDER BY)
SELECT c.carrier_code,
       c.carrier_name,
       COUNT(*)                                        AS delayed_flights,
       SUM(dc.carrier_delay)                           AS carrier_min,
       SUM(dc.weather_delay)                           AS weather_min,
       SUM(dc.nas_delay)                               AS nas_min,
       SUM(dc.security_delay)                          AS security_min,
       SUM(dc.late_aircraft_delay)                     AS late_aircraft_min,
       ROUND(100 * SUM(dc.late_aircraft_delay)
             / SUM(dc.carrier_delay + dc.weather_delay + dc.nas_delay
                   + dc.security_delay + dc.late_aircraft_delay), 1) AS late_aircraft_share_pct
FROM flight_delay_cause dc
JOIN flight f  ON f.flight_id = dc.flight_id
JOIN carrier c ON c.carrier_code = f.carrier_code
WHERE f.flight_date BETWEEN %(date_from)s AND %(date_to)s
GROUP BY c.carrier_code, c.carrier_name
ORDER BY late_aircraft_share_pct DESC
