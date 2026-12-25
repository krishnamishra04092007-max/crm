CREATE SCHEMA philco;
REVOKE ALL ON SCHEMA philco FROM PUBLIC;

CREATE TABLE philco.practice_areas (
    id text PRIMARY KEY, name text NOT NULL UNIQUE, description text NOT NULL,
    billing_model text NOT NULL, headcount integer NOT NULL CHECK (headcount >= 0),
    monthly_target_hours numeric(12,2) NOT NULL CHECK (monthly_target_hours >= 0)
);

CREATE TABLE philco.billing_rates (
    id text PRIMARY KEY, practice_area_id text NOT NULL REFERENCES philco.practice_areas,
    seniority text NOT NULL, role_title text NOT NULL,
    hourly_rate_usd numeric(12,2) NOT NULL CHECK (hourly_rate_usd >= 0),
    UNIQUE (practice_area_id, seniority, role_title)
);

CREATE TABLE philco.clients (
    id text PRIMARY KEY, name text NOT NULL, industry text NOT NULL, lead_partner text NOT NULL,
    office text NOT NULL, status text NOT NULL CHECK (status IN ('active','inactive')),
    retainer_usd numeric(15,2) NOT NULL CHECK (retainer_usd >= 0),
    billed_ytd_usd numeric(15,2) NOT NULL DEFAULT 0 CHECK (billed_ytd_usd >= 0)
);

CREATE TABLE philco.matters (
    id text PRIMARY KEY, client_id text NOT NULL REFERENCES philco.clients,
    practice_area_id text NOT NULL REFERENCES philco.practice_areas, name text NOT NULL,
    lead text NOT NULL, office text NOT NULL, open_date date NOT NULL,
    status text NOT NULL CHECK (status IN ('open','closed','on_hold')),
    budget_cap_usd numeric(15,2) NOT NULL CHECK (budget_cap_usd >= 0),
    wip_usd numeric(15,2) NOT NULL DEFAULT 0 CHECK (wip_usd >= 0),
    UNIQUE (id, client_id)
);

CREATE TABLE philco.tasks (
    id text PRIMARY KEY, team text NOT NULL CHECK (team IN ('Task Team 1','Task Team 2','HR Operations')),
    matter_id text REFERENCES philco.matters, title text NOT NULL,
    practice text NOT NULL CHECK (practice IN ('litigation','corporate','hr')),
    status text NOT NULL CHECK (status IN ('assigned','in_progress','in_review','approved','filed')),
    owner text NOT NULL, assignee text NOT NULL, reviewer text NOT NULL, office text NOT NULL,
    created_at timestamp NOT NULL, due date NOT NULL CHECK (due >= created_at::date),
    hours_logged numeric(10,2) NOT NULL CHECK (hours_logged >= 0),
    hourly_rate_usd numeric(12,2) NOT NULL CHECK (hourly_rate_usd >= 0),
    summary text NOT NULL, steps jsonb NOT NULL CHECK (jsonb_typeof(steps) = 'array'),
    resources jsonb NOT NULL CHECK (jsonb_typeof(resources) = 'array'),
    visible_to text[] NOT NULL CHECK (visible_to <@ ARRAY['manager','hr','intern']),
    CHECK ((team = 'HR Operations' AND matter_id IS NULL AND practice = 'hr')
        OR (team <> 'HR Operations' AND matter_id IS NOT NULL AND practice <> 'hr'))
);

CREATE TABLE philco.messages (
    id text PRIMARY KEY, sender text NOT NULL, sender_title text NOT NULL, subject text NOT NULL,
    channel text NOT NULL, sent_at timestamp NOT NULL, unread boolean NOT NULL,
    thread jsonb NOT NULL CHECK (jsonb_typeof(thread) = 'array'),
    visible_to text[] NOT NULL CHECK (visible_to <@ ARRAY['manager','hr','intern']),
    task_id text REFERENCES philco.tasks
);

CREATE TABLE philco.handbook (
    id text PRIMARY KEY, category text NOT NULL, title text NOT NULL, summary text NOT NULL,
    read_time_min integer NOT NULL CHECK (read_time_min > 0),
    steps jsonb NOT NULL CHECK (jsonb_typeof(steps) = 'array'),
    visible_to text[] NOT NULL CHECK (visible_to <@ ARRAY['manager','hr','intern'])
);

CREATE TABLE philco.faqs (id integer PRIMARY KEY, question text NOT NULL, answer text NOT NULL);

CREATE TABLE philco.invoices (
    id text PRIMARY KEY, matter_id text NOT NULL REFERENCES philco.matters,
    client_id text NOT NULL REFERENCES philco.clients, billed_date date NOT NULL,
    billed_hours numeric(10,2) NOT NULL CHECK (billed_hours >= 0),
    amount_billed_usd numeric(15,2) NOT NULL CHECK (amount_billed_usd >= 0),
    status text NOT NULL CHECK (status IN ('paid','pending','overdue')),
    due_date date NOT NULL CHECK (due_date > billed_date),
    paid_date date CHECK (paid_date >= billed_date),
    FOREIGN KEY (matter_id, client_id) REFERENCES philco.matters(id, client_id),
    CHECK ((status = 'paid') = (paid_date IS NOT NULL))
);

CREATE TABLE philco.passage (
    id bigint PRIMARY KEY, task_id text NOT NULL REFERENCES philco.tasks,
    section integer NOT NULL CHECK (section > 0),
    kind text NOT NULL CHECK (kind IN ('review_note','checklist','handoff','reference')),
    title text NOT NULL, body text NOT NULL CHECK (length(body) > 0),
    search_vector tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english'::regconfig, title),'A') ||
        setweight(to_tsvector('english'::regconfig, body),'B')
    ) STORED,
    UNIQUE (task_id, section)
);

CREATE TABLE philco.dataset_release (
    id integer PRIMARY KEY CHECK (id = 1),
    generator_version text NOT NULL,
    as_of date NOT NULL,
    target_bytes bigint NOT NULL,
    body_bytes bigint NOT NULL CHECK (body_bytes > 0 AND body_bytes <= target_bytes),
    passage_count bigint NOT NULL CHECK (passage_count > 0),
    content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    installed_at timestamptz NOT NULL DEFAULT now()
);
