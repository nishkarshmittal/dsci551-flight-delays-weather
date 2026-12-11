-- Q3 Worst routes (rewritten after experiment E7b)
-- Same question as q03. Aggregating `flight` by (origin_id, dest_id) first and
-- joining the ~6,000 route groups to `airport` afterwards avoids two airport
-- lookups for every one of ~6.9M flight rows, and lets an index ordered by
-- (origin_id, dest_id) feed the GROUP BY directly.
SELECT o.iata_code     AS origin,
       d.iata_code     AS dest,
       r.flights,
       r.avg_arr_delay,
       r.pct_late_15
FROM (SELECT origin_id, dest_id,
             COUNT(*)                               AS flights,
             ROUND(AVG(arr_delay), 1)               AS avg_arr_delay,
             ROUND(100 * AVG(arr_delay >= 15), 1)   AS pct_late_15
      FROM flight
      WHERE flight_date BETWEEN %(date_from)s AND %(date_to)s
        AND cancelled = 0 AND diverted = 0
      GROUP BY origin_id, dest_id
      HAVING COUNT(*) >= %(min_flights)s) AS r
JOIN airport o ON o.airport_id = r.origin_id
JOIN airport d ON d.airport_id = r.dest_id
ORDER BY r.avg_arr_delay DESC
LIMIT 20
