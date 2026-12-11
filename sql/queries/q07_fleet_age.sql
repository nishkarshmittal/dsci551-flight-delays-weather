-- Q7 Fleet age
-- Do older aircraft of the same family arrive later or divert more often?
-- (3-way join flight -> aircraft -> aircraft_model, GROUP BY family and age
-- band, HAVING, ORDER BY)
SELECT am.model_family,
       CASE
         WHEN YEAR(f.flight_date) - a.year_mfr < 5  THEN '0-4 yrs'
         WHEN YEAR(f.flight_date) - a.year_mfr < 10 THEN '5-9 yrs'
         WHEN YEAR(f.flight_date) - a.year_mfr < 15 THEN '10-14 yrs'
         WHEN YEAR(f.flight_date) - a.year_mfr < 20 THEN '15-19 yrs'
         ELSE '20+ yrs'
       END                                   AS age_band,
       COUNT(*)                              AS flights,
       COUNT(DISTINCT f.tail_number)         AS aircraft,
       ROUND(AVG(f.arr_delay), 1)            AS avg_arr_delay,
       ROUND(100 * AVG(f.diverted), 3)       AS diversion_pct,
       ROUND(100 * AVG(f.cancelled), 2)      AS cancel_pct
FROM flight f
JOIN aircraft a        ON a.tail_number = f.tail_number
JOIN aircraft_model am ON am.model_code = a.model_code
WHERE f.flight_date BETWEEN %(date_from)s AND %(date_to)s
  AND a.year_mfr IS NOT NULL
GROUP BY am.model_family, age_band
HAVING COUNT(*) >= %(min_flights)s
ORDER BY am.model_family, MIN(YEAR(f.flight_date) - a.year_mfr)
