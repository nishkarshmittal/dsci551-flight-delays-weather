-- Q1 Departure board
-- Which departures from airport X in a date window left more than N minutes
-- late, worst first?  (selection on origin + date range + delay, 3-way join,
-- ORDER BY ... LIMIT)
SELECT f.flight_date,
       f.crs_dep_time,
       f.carrier_code,
       f.flight_number,
       d.iata_code   AS dest,
       f.dep_delay,
       f.tail_number
FROM flight f
JOIN airport o ON o.airport_id = f.origin_id
JOIN airport d ON d.airport_id = f.dest_id
WHERE o.iata_code = %(airport)s
  AND f.flight_date BETWEEN %(date_from)s AND %(date_to)s
  AND f.dep_delay > %(min_delay)s
ORDER BY f.dep_delay DESC
LIMIT 50
