-- Q3 Worst routes
-- Among routes with at least N completed flights in the window, which have
-- the highest average arrival delay?
-- (selection, GROUP BY two columns, HAVING, 3-way join, ORDER BY ... LIMIT)
SELECT o.iata_code                        AS origin,
       d.iata_code                        AS dest,
       COUNT(*)                           AS flights,
       ROUND(AVG(f.arr_delay), 1)         AS avg_arr_delay,
       ROUND(100 * AVG(f.arr_delay >= 15), 1) AS pct_late_15
FROM flight f
JOIN airport o ON o.airport_id = f.origin_id
JOIN airport d ON d.airport_id = f.dest_id
WHERE f.flight_date BETWEEN %(date_from)s AND %(date_to)s
  AND f.cancelled = 0 AND f.diverted = 0
GROUP BY f.origin_id, f.dest_id
HAVING COUNT(*) >= %(min_flights)s
ORDER BY avg_arr_delay DESC
LIMIT 20
