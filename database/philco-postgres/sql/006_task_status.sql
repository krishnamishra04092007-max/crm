-- Idempotent task status update policy and transition guard for Philco (PostgreSQL 17).

GRANT UPDATE (status) ON philco.tasks TO philco_manager, philco_hr, philco_intern;

DROP POLICY IF EXISTS task_update ON philco.tasks;
CREATE POLICY task_update ON philco.tasks FOR UPDATE
    USING (
        pg_has_role(current_user, 'philco_manager', 'USAGE')
        OR (pg_has_role(current_user, 'philco_hr', 'USAGE') AND 'hr' = ANY(visible_to))
        OR (pg_has_role(current_user, 'philco_intern', 'USAGE') AND 'intern' = ANY(visible_to) AND team = 'Task Team 1')
    )
    WITH CHECK (
        pg_has_role(current_user, 'philco_manager', 'USAGE')
        OR (pg_has_role(current_user, 'philco_hr', 'USAGE') AND 'hr' = ANY(visible_to))
        OR (pg_has_role(current_user, 'philco_intern', 'USAGE') AND 'intern' = ANY(visible_to) AND team = 'Task Team 1')
    );

CREATE OR REPLACE FUNCTION philco.enforce_task_status_update() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $$
BEGIN
    IF NEW.id IS DISTINCT FROM OLD.id
        OR NEW.team IS DISTINCT FROM OLD.team
        OR NEW.matter_id IS DISTINCT FROM OLD.matter_id
        OR NEW.title IS DISTINCT FROM OLD.title
        OR NEW.practice IS DISTINCT FROM OLD.practice
        OR NEW.owner IS DISTINCT FROM OLD.owner
        OR NEW.assignee IS DISTINCT FROM OLD.assignee
        OR NEW.reviewer IS DISTINCT FROM OLD.reviewer
        OR NEW.office IS DISTINCT FROM OLD.office
        OR NEW.created_at IS DISTINCT FROM OLD.created_at
        OR NEW.due IS DISTINCT FROM OLD.due
        OR NEW.hours_logged IS DISTINCT FROM OLD.hours_logged
        OR NEW.hourly_rate_usd IS DISTINCT FROM OLD.hourly_rate_usd
        OR NEW.summary IS DISTINCT FROM OLD.summary
        OR NEW.steps IS DISTINCT FROM OLD.steps
        OR NEW.resources IS DISTINCT FROM OLD.resources
        OR NEW.visible_to IS DISTINCT FROM OLD.visible_to
    THEN
        RAISE EXCEPTION 'Only philco.tasks.status may be modified'
            USING ERRCODE = '42501';
    END IF;

    IF pg_has_role(current_user, 'philco_manager', 'USAGE') THEN
        RETURN NEW;
    END IF;

    IF (OLD.status = 'assigned' AND NEW.status = 'in_progress')
        OR (OLD.status = 'in_progress' AND NEW.status = 'in_review')
        OR (OLD.status = 'in_review' AND NEW.status = 'in_progress')
    THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION 'Role % cannot transition task status from % to %',
        current_user, OLD.status, NEW.status
        USING ERRCODE = '42501';
END;
$$;

DROP TRIGGER IF EXISTS task_status_update_guard ON philco.tasks;
CREATE TRIGGER task_status_update_guard
    BEFORE UPDATE ON philco.tasks
    FOR EACH ROW EXECUTE FUNCTION philco.enforce_task_status_update();
