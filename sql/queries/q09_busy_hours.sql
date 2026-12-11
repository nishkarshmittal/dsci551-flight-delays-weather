-- Q9 Busy hours
-- At airport X, how many departures are scheduled in each local hour of the
-- day, and how punctual is each hour?  (selection, GROUP BY, ORDER BY;
-- candidate for a covering index)
SELECT f.sched_dep_hour                      AS local_hour,
       COUNT(*)                              AS departures,
       ROUND(100 * AVG(f.dep_delay < 15), 1) AS on_time_dep_pct,
       ROUND(AVG(f.dep_delay), 1)            AS avg_dep_delay,
       ROUND(100 * AVG(f.cancelled), 2)      AS cancel_pct
FROM flight f
JOIN airport o ON o.airport_id = f.origin_id
WHERE o.iata_code = %(airport)s
GROUP BY f.sched_dep_hour
ORDER BY local_hour
