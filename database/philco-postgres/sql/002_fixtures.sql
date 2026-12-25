INSERT INTO philco.practice_areas VALUES
 ('PA-01','Commercial Litigation','Business disputes and evidence review.','hourly',24,2600),
 ('PA-02','Commercial Contracts','Vendor terms and contract negotiation.','fixed',19,2050),
 ('PA-03','Employment','Workplace policies and investigations.','hourly',14,1500),
 ('PA-04','Real Estate','Leasing and commercial property diligence.','hybrid',16,1740);

INSERT INTO philco.billing_rates
SELECT p.id || '-' || r.code, p.id, r.seniority, r.title, r.base_rate + 15 * right(p.id,2)::int
FROM philco.practice_areas p
CROSS JOIN (VALUES ('01','junior','Paralegal',110), ('02','mid','Associate',225),
                   ('03','senior','Senior Associate',315), ('04','partner','Partner',410))
    r(code,seniority,title,base_rate);

INSERT INTO philco.clients (id,name,industry,lead_partner,office,status,retainer_usd)
SELECT 'CL-' || to_char(n,'FM00000'), 'Fictional Client ' || to_char(n,'FM00000'),
       (ARRAY['Manufacturing','Logistics','Software','Energy','Retail','Healthcare'])[1+n%6],
       'Demo Partner ' || to_char(1+n%24,'FM00'),
       (ARRAY['West Office','Central Office','East Office'])[1+n%3],
       CASE WHEN n%19=0 THEN 'inactive' ELSE 'active' END, 2500+(n%36)*250
FROM generate_series(1,2400) AS s(n);

INSERT INTO philco.matters (id,client_id,practice_area_id,name,lead,office,open_date,status,budget_cap_usd)
SELECT 'MAT-' || to_char(n,'FM00000'), c.id, 'PA-' || to_char(1+((n-1)/2400+n)%4,'FM00'),
       'Fictional Engagement ' || to_char(n,'FM00000'), c.lead_partner, c.office,
       date '2023-01-15' + n%700,
       CASE WHEN n%11=0 OR c.status='inactive' THEN 'closed' WHEN n%13=0 THEN 'on_hold' ELSE 'open' END,
       10500+(n%78)*350
FROM generate_series(1,9600) AS s(n)
JOIN philco.clients c ON c.id='CL-' || to_char(1+(n-1)%2400,'FM00000');

WITH billed AS (
    SELECT n, 'MAT-' || to_char(1+(n-1)%9600,'FM00000') AS matter_id,
           (date '2025-01-01' + make_interval(months=>((n-1)+(n-1)/9600*5)%12))::date + (n*13)%26 AS on_day,
           (4+(n*17)%85)/4.0 AS hours
    FROM generate_series(1,48000) AS s(n)
), settled AS (
    SELECT *, CASE WHEN n%5<>0 THEN least(on_day+4+n%21,date '2025-12-31') END AS paid
    FROM billed
)
INSERT INTO philco.invoices
SELECT 'INV-' || to_char(n,'FM000000'), m.id, m.client_id, on_day, hours,
       round(hours*r.hourly_rate_usd,2),
       CASE WHEN paid IS NOT NULL THEN 'paid' WHEN on_day+30<date '2025-12-31' THEN 'overdue' ELSE 'pending' END,
       on_day+30, paid
FROM settled s JOIN philco.matters m ON m.id=s.matter_id
JOIN philco.billing_rates r ON r.practice_area_id=m.practice_area_id AND r.seniority='mid';

UPDATE philco.clients c SET billed_ytd_usd=b.total
FROM (SELECT client_id,sum(amount_billed_usd) AS total FROM philco.invoices
      WHERE billed_date BETWEEN date '2025-01-01' AND date '2025-12-31' GROUP BY client_id) b
WHERE b.client_id=c.id;

WITH work AS (
    SELECT n, m.*, r.hourly_rate_usd AS rate, n%17=0 AS hr_task,
           date '2025-01-02' + (n*19+n/365)%338 AS work_day,
           (ARRAY['Source inventory','Timeline review','Evidence check','Reviewer handoff',
                  'Version reconciliation','Action register'])[1+(n/7+n)%6] AS stage
    FROM generate_series(1,24000) AS s(n)
    JOIN philco.matters m ON m.id='MAT-' || to_char(1+(n*97+n/9600)%9600,'FM00000')
    JOIN philco.billing_rates r ON r.practice_area_id=m.practice_area_id AND r.seniority='mid'
)
INSERT INTO philco.tasks
SELECT 'T-' || to_char(n,'FM000000'),
       CASE WHEN hr_task THEN 'HR Operations' WHEN n%3=0 THEN 'Task Team 2' ELSE 'Task Team 1' END,
       CASE WHEN hr_task THEN NULL ELSE id END, stage || ' / work item ' || to_char(n,'FM000000'),
       CASE WHEN hr_task THEN 'hr' WHEN practice_area_id IN ('PA-01','PA-03') THEN 'litigation' ELSE 'corporate' END,
       (ARRAY['assigned','in_progress','in_review','approved','filed'])[1+(n+n/5)%5],
       CASE WHEN hr_task THEN 'Demo People Operations Lead' ELSE lead END,
       'Demo Analyst ' || to_char(1+n%160,'FM000'),'Demo Reviewer ' || to_char(1+n%34,'FM00'),
       CASE WHEN hr_task THEN 'Central Office' ELSE office END, work_day + time '09:00',
       work_day+3+n%17, (n%35)/4.0, CASE WHEN hr_task THEN 0 ELSE rate END,
       stage || ' for a fictional ' || CASE WHEN hr_task THEN 'people operations request.' ELSE 'matter workflow.' END,
       jsonb_build_array('Check source dates','Reconcile open items','Record the reviewer decision'),
       jsonb_build_array('Demo source register','Working checklist'),
       CASE WHEN hr_task THEN ARRAY['manager','hr']
            WHEN n%3=0 AND n%7=0 THEN ARRAY['manager','hr']
            WHEN n%3=0 THEN ARRAY['manager'] WHEN n%7=0 THEN ARRAY['manager','hr','intern']
            ELSE ARRAY['manager','intern'] END
FROM work;

UPDATE philco.matters m SET wip_usd=w.amount
FROM (SELECT matter_id, sum(hours_logged*hourly_rate_usd) AS amount FROM philco.tasks
      WHERE status IN ('in_progress','in_review') AND matter_id IS NOT NULL GROUP BY matter_id) w
WHERE m.id=w.matter_id;

INSERT INTO philco.messages
SELECT replace(t.id,'T-','MSG-'), t.assignee,
       CASE WHEN team='HR Operations' THEN 'People Operations Analyst' ELSE 'Practice Analyst' END,
       'Status update / ' || title, CASE WHEN team='HR Operations' THEN 'operations' ELSE 'case-room' END,
       created_at+interval '3 hours', status='assigned',
       jsonb_build_array(summary, 'The checkpoint is ' || due || '. Record each open item and owner.',
                         reviewer || ' will confirm the next review decision.'),
       visible_to, id
FROM philco.tasks t;

INSERT INTO philco.handbook VALUES
 ('HB-01','Intake','Open a fictional matter','Review the intake record and assign an owner.',4,jsonb_build_array('Confirm scope','Select a practice'),ARRAY['manager','intern']),
 ('HB-02','Records','Version a working file','Retain the source version with reviewer notes.',3,jsonb_build_array('Record version','Add reviewer link'),ARRAY['manager','hr','intern']),
 ('HB-03','People','Coordinate onboarding','Track staff training and approvals.',5,jsonb_build_array('Assign an owner','Check acknowledgments'),ARRAY['hr']),
 ('HB-04','Billing','Review invoices','Reconcile billed totals and payment status.',4,jsonb_build_array('Confirm matter','Compare due dates'),ARRAY['manager']),
 ('HB-05','Tasks','Prepare the handoff','Capture open issues and deadlines.',3,jsonb_build_array('List owners','Set review dates'),ARRAY['manager','intern']),
 ('HB-06','Operations','Escalate a task','Find the current owner and record the decision.',4,jsonb_build_array('Read task status','Log the decision'),ARRAY['manager','hr','intern']);

INSERT INTO philco.faqs VALUES
 (1,'Where are my tasks?','Open the task list to see work permitted for your role.'),
 (2,'How do I prepare a review handoff?','Use the handbook checklist and include open issues.'),
 (3,'What does pending mean?','The invoice remains unpaid within its payment window on the reporting date.'),
 (4,'What data does this environment contain?','The database contains synthetic clients, matters, and workflow records.');
