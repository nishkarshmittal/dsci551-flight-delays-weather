-- Q7 Fleet age (rewritten after experiment E6)
-- Same question and output as q07. Flights are first summarized per aircraft
-- and calendar year (~12k rows), and only that summary is joined to the
-- aircraft dimensions. The original joins all 7M flights to `aircraft` and then
-- sorts 6.8M joined rows because of COUNT(DISTINCT tail_number).
-- The SET_VAR hint makes this statement's internal temporary tables use the
-- MEMORY engine: grouping 7M rows on the VARCHAR tail_number takes ~26 s in
-- MySQL 8.0's default TempTable engine and ~5 s in MEMORY (see report, E6).
SELECT /*+ SET_VAR(internal_tmp_mem_storage_engine = MEMORY) */
       am.model_family,
       CASE
         WHEN t.yr - a.year_mfr < 5  THEN '0-4 yrs'
         WHEN t.yr - a.year_mfr < 10 THEN '5-9 yrs'
         WHEN t.yr - a.year_mfr < 15 THEN '10-14 yrs'
         WHEN t.yr - a.year_mfr < 20 THEN '15-19 yrs'
         ELSE '20+ yrs'
       END                                                  AS age_band,
       SUM(t.flights)                                       AS flights,
       COUNT(DISTINCT t.tail_number)                        AS aircraft,
       ROUND(SUM(t.sum_arr_delay) / SUM(t.n_arr_delay), 1)  AS avg_arr_delay,
       ROUND(100 * SUM(t.diverted) / SUM(t.flights), 3)     AS diversion_pct,
       ROUND(100 * SUM(t.cancelled) / SUM(t.flights), 2)    AS cancel_pct
FROM (SELECT tail_number,
             YEAR(flight_date)  AS yr,
             COUNT(*)           AS flights,
             SUM(arr_delay)     AS sum_arr_delay,
             COUNT(arr_delay)   AS n_arr_delay,
             SUM(diverted)      AS diverted,
             SUM(cancelled)     AS cancelled
      FROM flight
      WHERE flight_date BETWEEN %(date_from)s AND %(date_to)s
        AND tail_number IS NOT NULL
      GROUP BY tail_number, yr) AS t
JOIN aircraft a        ON a.tail_number = t.tail_number
JOIN aircraft_model am ON am.model_code = a.model_code
WHERE a.year_mfr IS NOT NULL
GROUP BY am.model_family, age_band
HAVING SUM(t.flights) >= %(min_flights)s
ORDER BY am.model_family, MIN(t.yr - a.year_mfr)
