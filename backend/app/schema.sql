CREATE TABLE IF NOT EXISTS sources (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    host text UNIQUE NOT NULL,
    entry_url text NOT NULL,
    path_prefix text NOT NULL,
    organization text NOT NULL,
    policy_url text NOT NULL,
    policy_notes text NOT NULL,
    reviewed_until date NOT NULL,
    enabled boolean NOT NULL DEFAULT true,
    primary_source boolean NOT NULL DEFAULT false,
    auto_publish boolean NOT NULL DEFAULT false,
    interval_seconds int NOT NULL CHECK (interval_seconds BETWEEN 1800 AND 86400),
    delay_seconds int NOT NULL CHECK (delay_seconds BETWEEN 2 AND 30),
    next_due timestamptz NOT NULL DEFAULT now(),
    last_attempt timestamptz,
    last_success timestamptz
);
CREATE TABLE IF NOT EXISTS cycles (
    slot timestamptz PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS candidates (
    url text NOT NULL,
    route text NOT NULL,
    parent text NOT NULL,
    discovered_at timestamptz NOT NULL DEFAULT now(),
    rank int,
    PRIMARY KEY (url, route, parent)
);
CREATE TABLE IF NOT EXISTS jobs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slot timestamptz NOT NULL REFERENCES cycles(slot),
    source_id bigint REFERENCES sources(id),
    target text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('index','notice','search')),
    state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','running','done','failed')),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_until timestamptz,
    lease_owner uuid,
    attempts int NOT NULL DEFAULT 0,
    last_error text,
    completed_at timestamptz,
    depth smallint NOT NULL DEFAULT 0 CHECK (depth BETWEEN 0 AND 2),
    UNIQUE (slot, target, kind)
);
CREATE INDEX IF NOT EXISTS jobs_due ON jobs(state, available_at, id);
CREATE TABLE IF NOT EXISTS workers (
    id uuid PRIMARY KEY,
    last_seen timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS search_usage (
    day date NOT NULL,
    provider text NOT NULL,
    calls int NOT NULL CHECK (calls > 0),
    PRIMARY KEY(day, provider)
);
CREATE TABLE IF NOT EXISTS documents (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id bigint NOT NULL REFERENCES sources(id),
    job_id bigint NOT NULL REFERENCES jobs(id),
    original_url text NOT NULL,
    final_url text NOT NULL,
    sha256 char(64) NOT NULL,
    media_type text NOT NULL,
    fetched_at timestamptz NOT NULL,
    first_fetched_at timestamptz NOT NULL,
    parser_version int NOT NULL,
    UNIQUE (final_url, sha256, parser_version)
);
CREATE TABLE IF NOT EXISTS opportunities (
    id uuid PRIMARY KEY,
    url text NOT NULL UNIQUE,
    source_id bigint NOT NULL REFERENCES sources(id),
    document_id bigint NOT NULL REFERENCES documents(id),
    category text NOT NULL,
    title text NOT NULL,
    search_text text NOT NULL,
    deadline date,
    evidence jsonb NOT NULL,
    state text NOT NULL CHECK (state IN ('published','review','retracted')),
    checked_at timestamptz NOT NULL,
    recheck_needed boolean NOT NULL DEFAULT false,
    CHECK (state <> 'published' OR deadline IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS opportunity_browse ON opportunities(state, deadline, id);
CREATE TABLE IF NOT EXISTS assessments (
    job_id bigint PRIMARY KEY REFERENCES jobs(id),
    document_id bigint NOT NULL REFERENCES documents(id),
    decision text NOT NULL CHECK (decision IN ('published','review','irrelevant','duplicate')),
    evidence jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS moderation (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    opportunity_id uuid NOT NULL REFERENCES opportunities(id),
    document_id bigint NOT NULL REFERENCES documents(id),
    decision text NOT NULL CHECK (decision IN ('approve','reject','retract')),
    reason text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS moderation_document ON moderation(opportunity_id, document_id);
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS depth smallint NOT NULL DEFAULT 0 CHECK (depth BETWEEN 0 AND 2);
ALTER TABLE opportunities ADD COLUMN IF NOT EXISTS recheck_needed boolean NOT NULL DEFAULT false;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS cooldown_until timestamptz;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS allowed_path_prefixes text[];
ALTER TABLE sources ADD COLUMN IF NOT EXISTS organization_type text NOT NULL DEFAULT 'other';
ALTER TABLE sources ADD COLUMN IF NOT EXISTS policy_status text NOT NULL DEFAULT 'approved'
    CHECK (policy_status IN ('pending','approved'));
ALTER TABLE sources ADD COLUMN IF NOT EXISTS managed_by_catalog boolean NOT NULL DEFAULT false;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS enabled_override boolean;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS auto_publish_override boolean;
CREATE TABLE IF NOT EXISTS source_settings_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id bigint NOT NULL REFERENCES sources(id),
    changed_at timestamptz NOT NULL DEFAULT now(),
    reason text NOT NULL CHECK (length(trim(reason)) BETWEEN 3 AND 500),
    enabled_before boolean NOT NULL,
    enabled_after boolean NOT NULL,
    auto_publish_before boolean NOT NULL,
    auto_publish_after boolean NOT NULL
);
ALTER TABLE opportunities ADD COLUMN IF NOT EXISTS deadline_precision text NOT NULL DEFAULT 'unknown';
ALTER TABLE opportunities ADD COLUMN IF NOT EXISTS fields jsonb NOT NULL DEFAULT '{}'::jsonb;
CREATE TABLE IF NOT EXISTS opportunity_observations (
    opportunity_id uuid NOT NULL REFERENCES opportunities(id),
    document_id bigint NOT NULL REFERENCES documents(id),
    observed_at timestamptz NOT NULL,
    PRIMARY KEY(opportunity_id, document_id)
);
CREATE TABLE IF NOT EXISTS robots_cache (
    host text NOT NULL,
    agent text NOT NULL,
    rules jsonb NOT NULL,
    expires_at timestamptz NOT NULL,
    PRIMARY KEY(host, agent)
);
CREATE TABLE IF NOT EXISTS service_heartbeats (
    service text PRIMARY KEY,
    last_seen timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS score smallint NOT NULL DEFAULT 0;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
ALTER TABLE opportunities DROP CONSTRAINT IF EXISTS opportunities_state_check;
ALTER TABLE opportunities ADD CONSTRAINT opportunities_state_check
    CHECK (state IN ('published','review','date_review','retracted'));
ALTER TABLE assessments DROP CONSTRAINT IF EXISTS assessments_decision_check;
ALTER TABLE assessments ADD CONSTRAINT assessments_decision_check
    CHECK (decision IN ('published','review','date_review','irrelevant','duplicate'));
