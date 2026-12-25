CREATE INDEX client_matter_idx ON philco.matters(client_id);
CREATE INDEX invoice_date_idx ON philco.invoices(billed_date,client_id);
CREATE INDEX invoice_matter_idx ON philco.invoices(matter_id);
CREATE INDEX task_matter_idx ON philco.tasks(matter_id);
CREATE INDEX task_team_due_idx ON philco.tasks(team,due);
CREATE INDEX message_task_idx ON philco.messages(task_id);
CREATE INDEX passage_text_idx ON philco.passage USING gin(search_vector);

DO $roles$
DECLARE group_name text;
BEGIN
    FOREACH group_name IN ARRAY ARRAY['philco_manager','philco_hr','philco_intern'] LOOP
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname=group_name) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOBYPASSRLS',group_name);
        ELSIF EXISTS (
            SELECT FROM pg_roles WHERE rolname=group_name
                AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication)
        ) THEN
            RAISE EXCEPTION 'Philco group % has unexpected permissions',group_name;
        END IF;
    END LOOP;
END
$roles$;

CREATE FUNCTION philco.has_visibility(tags text[]) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog
RETURN (tags @> ARRAY['manager'] AND pg_has_role(current_user,'philco_manager','USAGE'))
    OR (tags @> ARRAY['hr'] AND pg_has_role(current_user,'philco_hr','USAGE'))
    OR (tags @> ARRAY['intern'] AND pg_has_role(current_user,'philco_intern','USAGE'));

ALTER TABLE philco.tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE philco.messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE philco.handbook ENABLE ROW LEVEL SECURITY;
ALTER TABLE philco.passage ENABLE ROW LEVEL SECURITY;

CREATE POLICY task_read ON philco.tasks FOR SELECT USING (
    pg_has_role(current_user,'philco_manager','USAGE')
    OR (pg_has_role(current_user,'philco_hr','USAGE') AND (team='HR Operations' OR 'hr'=ANY(visible_to)))
    OR (pg_has_role(current_user,'philco_intern','USAGE') AND team='Task Team 1')
);
CREATE POLICY message_read ON philco.messages FOR SELECT USING (
    philco.has_visibility(visible_to) AND (task_id IS NULL OR EXISTS (
        SELECT FROM philco.tasks t WHERE t.id=messages.task_id
    ))
);
CREATE POLICY handbook_read ON philco.handbook FOR SELECT USING (philco.has_visibility(visible_to));
CREATE POLICY passage_read ON philco.passage FOR SELECT USING (
    EXISTS (SELECT FROM philco.tasks t WHERE t.id=passage.task_id)
);

GRANT USAGE ON SCHEMA philco TO philco_manager,philco_hr,philco_intern;
REVOKE ALL ON FUNCTION philco.has_visibility(text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION philco.has_visibility(text[]) TO philco_manager,philco_hr,philco_intern;
GRANT SELECT ON philco.tasks,philco.messages,philco.handbook,philco.faqs,philco.passage
    TO philco_manager,philco_hr,philco_intern;
GRANT SELECT ON philco.practice_areas,philco.billing_rates,philco.clients,philco.matters,
    philco.invoices,philco.dataset_release TO philco_manager;
GRANT SELECT (id,name,industry,lead_partner,office,status) ON philco.clients TO philco_hr;

ANALYZE philco.passage;
ANALYZE philco.tasks;
ANALYZE philco.messages;
ANALYZE philco.matters;
ANALYZE philco.invoices;
