-- Q8 National top-N delays
-- What were the N longest departure delays anywhere in the country in a
-- week, month or year?  (range selection, 3-way join, ORDER BY ... LIMIT:
-- top-N sort vs. index-provided order)
SELECT f.flight_date,
       f.carrier_code,
       f.flight_number,
       o.iata_code AS origin,
       d.iata_code AS dest,
       f.dep_delay
FROM flight f
JOIN airport o ON o.airport_id = f.origin_id
JOIN airport d ON d.airport_id = f.dest_id
WHERE f.flight_date BETWEEN %(date_from)s AND %(date_to)s
  AND f.dep_delay IS NOT NULL
ORDER BY f.dep_delay DESC
LIMIT %(n)s
