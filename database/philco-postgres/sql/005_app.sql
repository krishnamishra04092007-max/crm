-- Idempotent application-hardening migration for Philco (PostgreSQL 17).
-- Assumes role philco_app already exists (created/updated by setup.py).

GRANT philco_manager, philco_hr, philco_intern TO philco_app WITH INHERIT FALSE, SET TRUE;

GRANT USAGE ON SCHEMA philco TO philco_app;
GRANT EXECUTE ON FUNCTION philco.has_visibility(text[]) TO philco_app;

-- Hide billing rates (hourly_rate_usd) from non-manager roles while keeping hours_logged visible.
REVOKE SELECT ON philco.tasks FROM philco_hr, philco_intern, philco_app;
GRANT SELECT (
    id, team, matter_id, title, practice, status,
    owner, assignee, reviewer, office, created_at, due,
    hours_logged, summary, steps, resources, visible_to
) ON philco.tasks TO philco_hr, philco_intern, philco_app;
GRANT SELECT ON philco.tasks TO philco_manager;

-- Bare philco_app needs table-level SELECT on RLS-protected content tables so queries
-- without SET ROLE return 0 rows (via RLS) rather than permission denied, while
-- financial/client tables remain denied without SET ROLE philco_manager.
GRANT SELECT ON philco.messages, philco.handbook, philco.passage TO philco_app;

-- Consistent visible_to-based task_read policy.
DROP POLICY IF EXISTS task_read ON philco.tasks;
CREATE POLICY task_read ON philco.tasks FOR SELECT USING (
    pg_has_role(current_user, 'philco_manager', 'USAGE')
    OR (pg_has_role(current_user, 'philco_hr', 'USAGE') AND 'hr' = ANY(visible_to))
    OR (pg_has_role(current_user, 'philco_intern', 'USAGE') AND 'intern' = ANY(visible_to) AND team = 'Task Team 1')
);

-- Application users (seeded later by the backend; no default users or passwords here).
CREATE TABLE IF NOT EXISTS philco.app_user (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text NOT NULL,
    display_name text NOT NULL,
    role text NOT NULL CHECK (role IN ('manager', 'hr', 'intern')),
    password_hash text NOT NULL,
    active boolean NOT NULL DEFAULT true,
    session_version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_login_at timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS app_user_email_lower_idx ON philco.app_user (lower(email));

REVOKE ALL ON philco.app_user FROM PUBLIC, philco_manager, philco_hr, philco_intern;
GRANT SELECT, INSERT, UPDATE, DELETE ON philco.app_user TO philco_app;

-- Append-only audit log.
CREATE TABLE IF NOT EXISTS philco.audit_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT now(),
    actor_user_id uuid REFERENCES philco.app_user,
    actor_email text,
    actor_role text,
    action text NOT NULL,
    target text,
    detail jsonb NOT NULL DEFAULT '{}',
    outcome text NOT NULL CHECK (outcome IN ('allow', 'deny', 'error'))
);

CREATE OR REPLACE FUNCTION philco.prevent_audit_log_mutation() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $$
BEGIN
    RAISE EXCEPTION 'philco.audit_log is append-only; % is not permitted', TG_OP;
END;
$$;

DROP TRIGGER IF EXISTS audit_log_no_update_delete ON philco.audit_log;
CREATE TRIGGER audit_log_no_update_delete
    BEFORE UPDATE OR DELETE ON philco.audit_log
    FOR EACH ROW EXECUTE FUNCTION philco.prevent_audit_log_mutation();

REVOKE ALL ON philco.audit_log FROM PUBLIC, philco_hr, philco_intern;
REVOKE UPDATE, DELETE, TRUNCATE ON philco.audit_log FROM philco_app;
GRANT INSERT ON philco.audit_log TO philco_app;
GRANT SELECT ON philco.audit_log TO philco_manager;
