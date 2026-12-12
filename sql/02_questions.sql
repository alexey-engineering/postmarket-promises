-- name: overview
SELECT
    (SELECT COUNT(*) FROM raw_study) AS records,
    (SELECT COUNT(*) FROM study) AS studies,
    (SELECT COUNT(*) FROM study WHERE status = 'Submitted') AS submitted,
    (SELECT COUNT(*) FROM study WHERE status IN ('Fulfilled', 'Released')) AS closed_last_year,
    COUNT(*) AS owed,
    SUM(late_status) AS late_status,
    COUNT(first_due) AS with_deadline,
    SUM(past_first) AS past_first,
    SUM(past_published) AS past_published,
    SUM(past_first AND NOT late_status) AS past_but_on_time,
    SUM(late_status AND NOT past_first) AS late_before_deadline,
    SUM(years_past > 1) AS over_1_year,
    SUM(years_past > 5) AS over_5_years,
    SUM(years_past > 0.5) AS over_6_months,
    COUNT(DISTINCT company_key) AS companies
FROM owed;

-- name: statuses
SELECT status, COUNT(*) AS studies FROM study GROUP BY status ORDER BY studies DESC;

-- name: timeline
-- Owed studies by the year of their first deadline, open-ended at both sides.
SELECT
    MAX(MIN(CAST(STRFTIME('%Y', first_due) AS INTEGER), 2032), 2018) AS year,
    SUM(late_status) AS late,
    SUM(NOT late_status) AS on_time
FROM owed
WHERE first_due IS NOT NULL
GROUP BY 1
ORDER BY 1;

-- name: types
-- How many are past the deadline FDA shows today, and past the first deadline known.
SELECT
    type,
    COUNT(*) AS studies,
    COUNT(first_due) AS with_deadline,
    SUM(late_status) AS late,
    AVG(late_status) AS late_share,
    SUM(past_published) AS past_published,
    SUM(past_first) AS past_first,
    AVG(past_published) AS published_share,
    AVG(past_first) AS first_share
FROM owed
GROUP BY type
HAVING COUNT(first_due) >= 30
ORDER BY first_share DESC;

-- name: lateness
-- Median years past the first deadline.
SELECT AVG(years_past) AS median_years FROM (
    SELECT years_past, ROW_NUMBER() OVER (ORDER BY years_past) AS position, COUNT(*) OVER () AS total
    FROM owed
    WHERE past_first
)
WHERE position IN ((total + 1) / 2, (total + 2) / 2);

-- name: extensions
-- Pediatric studies with a granted extension, and how many still state their original deadline.
SELECT
    SUM(extended) AS extended,
    SUM(extended AND moved) AS recovered,
    SUM(extended AND NOT COALESCE(moved, 0)) AS not_recovered,
    SUM(moved) AS moved,
    AVG(CASE WHEN moved THEN (JULIANDAY(published_due) - JULIANDAY(first_due)) / 365.25 END) AS mean_years_added
FROM owed
WHERE type = 'Pediatric Research Equity Act';

-- name: companies
SELECT company_key, COUNT(*) AS studies, SUM(late_status) AS late, AVG(late_status) AS late_share,
    SUM(past_first) AS past_first, COUNT(DISTINCT product) AS products
FROM owed
GROUP BY company_key
HAVING COUNT(*) >= 15
ORDER BY late_share DESC, studies DESC, company_key;

-- name: concentration
-- Fewest companies that hold half of the late studies, and half of all owed studies.
WITH company AS (
    SELECT company_key, COUNT(*) AS n, SUM(late_status) AS late FROM owed GROUP BY company_key
), running AS (
    SELECT
        SUM(n) OVER (ORDER BY n DESC, company_key) AS n_before, SUM(n) OVER () AS n_all,
        SUM(late) OVER (ORDER BY late DESC, company_key) AS late_before, SUM(late) OVER () AS late_all
    FROM company
)
SELECT
    SUM(n_before * 2 < n_all) + 1 AS companies_half_owed,
    SUM(late_before * 2 < late_all) + 1 AS companies_half_late,
    COUNT(*) AS companies
FROM running;

-- name: oldest
SELECT study_id, product, company_key, type, status, first_due, years_past
FROM owed
WHERE past_first
ORDER BY first_due, study_id
LIMIT 15;
