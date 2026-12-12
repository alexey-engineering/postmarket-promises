-- One row per study. FDA repeats a study when it covers several drug applications;
-- type, status, dates and explanation are identical in every copy.
CREATE VIEW study AS
WITH ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY study_id ORDER BY application, company) AS copy
    FROM raw_study
)
SELECT
    study_id, company_key, product, center, type, status, explanation, approved, extended,
    due AS published_due,
    -- An extension for a pediatric study replaces the published deadline. Keep the earliest one known.
    MIN(due, COALESCE(original_due, due)) AS first_due,
    original_due IS NOT NULL AND original_due < due AS moved
FROM ranked
WHERE copy = 1;

-- Open studies whose final report has not reached FDA, measured on the day of the release.
CREATE VIEW owed AS
SELECT
    s.*,
    s.status IN ('Delayed', 'Terminated') AS late_status,
    s.first_due < r.day AS past_first,
    s.published_due < r.day AS past_published,
    (JULIANDAY(r.day) - JULIANDAY(s.first_due)) / 365.25 AS years_past
FROM study AS s CROSS JOIN release AS r
WHERE s.status IN ('Pending', 'Ongoing', 'Delayed', 'Terminated');
