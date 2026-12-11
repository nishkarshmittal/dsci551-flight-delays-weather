-- Q8 National top-N delays (rewritten after experiment E4c)
-- Same question as q08: the N longest departure delays nationwide in a window.
-- Sorting and LIMIT happen inside a derived table on `flight` alone, so MySQL
-- can use its priority-queue (top-N heap) filesort; only the N survivors are
-- joined to `airport`. In q08 the LIMIT sits above the two airport joins and
-- MySQL fully sorts every matching row (external merge sort) instead.
SELECT t.flight_date,
       t.carrier_code,
       t.flight_number,
       o.iata_code AS origin,
       d.iata_code AS dest,
       t.dep_delay
FROM (SELECT flight_date, carrier_code, flight_number, origin_id, dest_id, dep_delay
      FROM flight
      WHERE flight_date BETWEEN %(date_from)s AND %(date_to)s
        AND dep_delay IS NOT NULL
      ORDER BY dep_delay DESC
      LIMIT %(n)s) AS t
JOIN airport o ON o.airport_id = t.origin_id
JOIN airport d ON d.airport_id = t.dest_id
ORDER BY t.dep_delay DESC
