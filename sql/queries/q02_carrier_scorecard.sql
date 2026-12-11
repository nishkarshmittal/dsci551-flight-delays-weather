-- Q2 Carrier scorecard
-- For one carrier, what were the monthly on-time rate (arrived < 15 min late,
-- the BTS definition), average arrival delay and cancellation rate?
-- (selection on carrier, aggregation, GROUP BY month, ORDER BY)
SELECT YEAR(f.flight_date)                 AS yr,
       MONTH(f.flight_date)                AS mon,
       COUNT(*)                            AS flights,
       ROUND(100 * AVG(f.arr_delay < 15), 1) AS on_time_pct,
       ROUND(AVG(f.arr_delay), 1)          AS avg_arr_delay,
       ROUND(100 * AVG(f.cancelled), 2)    AS cancel_pct
FROM flight f
WHERE f.carrier_code = %(carrier)s
GROUP BY yr, mon
ORDER BY yr, mon
