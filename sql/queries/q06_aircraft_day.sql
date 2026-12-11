-- Q6 Aircraft day
-- In what order did one aircraft (tail number) fly its legs on a given day,
-- and how much arrival delay did each leg inherit from the previous one?
-- (equality selection, 3-way join, ORDER BY, window function LAG)
SELECT f.sched_dep_utc,
       f.carrier_code,
       f.flight_number,
       o.iata_code                                   AS origin,
       d.iata_code                                   AS dest,
       f.crs_dep_time                                AS sched_dep_local,
       f.dep_delay,
       f.arr_delay,
       LAG(f.arr_delay) OVER (ORDER BY f.sched_dep_utc) AS prev_leg_arr_delay
FROM flight f
JOIN airport o ON o.airport_id = f.origin_id
JOIN airport d ON d.airport_id = f.dest_id
WHERE f.tail_number = %(tail)s
  AND f.flight_date = %(date)s
ORDER BY f.sched_dep_utc
