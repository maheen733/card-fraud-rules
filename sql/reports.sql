-- name: outcomes
-- How many transactions were approved, sent to review or declined.
SELECT outcome,
       COUNT(*)                                   AS transactions,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM transactions), 2) AS pct
FROM transactions
GROUP BY outcome
ORDER BY transactions DESC;

-- name: rule_performance
-- Per rule: how often it fired and how many of those hits were labelled fraud.
-- Precision per rule helps decide which thresholds to tune.
SELECT a.rule,
       COUNT(*)                                        AS hits,
       SUM(CASE WHEN t.label <> '' THEN 1 ELSE 0 END)  AS fraud_hits,
       ROUND(1.0 * SUM(CASE WHEN t.label <> '' THEN 1 ELSE 0 END) / COUNT(*), 3) AS precision
FROM alerts a
JOIN transactions t USING (txn_id)
GROUP BY a.rule
ORDER BY hits DESC;

-- name: missed_by_pattern
-- Labelled fraud that was approved, grouped by injected pattern.
SELECT label AS pattern,
       COUNT(*) AS total,
       SUM(CASE WHEN outcome = 'APPROVE' THEN 1 ELSE 0 END) AS missed
FROM transactions
WHERE label <> ''
GROUP BY label
ORDER BY missed DESC, pattern;

-- name: daily_review_load
-- Analyst workload: transactions per day that need manual review.
SELECT substr(ts, 1, 10) AS day,
       SUM(CASE WHEN outcome = 'REVIEW' THEN 1 ELSE 0 END)  AS review,
       SUM(CASE WHEN outcome = 'DECLINE' THEN 1 ELSE 0 END) AS decline
FROM transactions
GROUP BY day
HAVING review + decline > 0
ORDER BY day;
