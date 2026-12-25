-- Run this script using the Philco manager login.
BEGIN READ ONLY;
SET LOCAL statement_timeout = '60s';

SELECT date_trunc('month',billed_date)::date AS billing_month,
       count(*) AS invoice_count, sum(billed_hours) AS hours,
       sum(amount_billed_usd) AS billed_usd,
       sum(amount_billed_usd) FILTER (WHERE status='paid') AS paid_usd,
       sum(amount_billed_usd) FILTER (WHERE status <> 'paid') AS outstanding_usd
FROM philco.invoices GROUP BY 1 ORDER BY 1;

WITH task_totals AS (
    SELECT matter_id,count(*) AS task_count FROM philco.tasks GROUP BY matter_id
), bill_totals AS (
    SELECT matter_id,sum(amount_billed_usd) AS billed FROM philco.invoices GROUP BY matter_id
)
SELECT m.id,m.name,c.name AS client,m.status,m.budget_cap_usd,m.wip_usd,
       coalesce(t.task_count,0) AS tasks,coalesce(i.billed,0) AS billed_usd
FROM philco.matters m JOIN philco.clients c ON c.id=m.client_id
LEFT JOIN task_totals t ON t.matter_id=m.id LEFT JOIN bill_totals i ON i.matter_id=m.id
ORDER BY m.wip_usd DESC,m.id LIMIT 10;

WITH q AS (SELECT websearch_to_tsquery('english','"blue lantern exhibit provenance"') AS terms)
SELECT 'philco:task:' || p.task_id || '#section-' || p.section AS citation,p.title,
       ts_rank_cd(p.search_vector,q.terms) AS rank
FROM philco.passage p CROSS JOIN q WHERE p.search_vector @@ q.terms
ORDER BY rank DESC,p.id LIMIT 5;

COMMIT;
