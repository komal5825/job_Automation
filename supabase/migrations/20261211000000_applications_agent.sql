-- Generated from Alembic revision 0006 (alembic upgrade 0005:0006 --sql) + RLS.

-- Running upgrade 0005 -> 0006

CREATE TABLE desktop_agents (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    agent_name VARCHAR(100) NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    agent_version VARCHAR(32), 
    status VARCHAR(16) NOT NULL, 
    last_seen_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (token_hash)
);

CREATE INDEX ix_desktop_agents_user_id ON desktop_agents (user_id);

CREATE TABLE applications (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    job_id UUID NOT NULL, 
    tailored_resume_id UUID, 
    dedupe_key VARCHAR(40) NOT NULL, 
    status VARCHAR(24) NOT NULL, 
    status_reason VARCHAR(500), 
    submission_timestamp TIMESTAMP WITH TIME ZONE, 
    submission_evidence JSONB NOT NULL, 
    platform_reference VARCHAR(200), 
    failure_reason VARCHAR(500), 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE CASCADE, 
    FOREIGN KEY(tailored_resume_id) REFERENCES tailored_resumes (id) ON DELETE SET NULL, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id, job_id)
);

CREATE INDEX ix_applications_dedupe_key ON applications (dedupe_key);

CREATE INDEX ix_applications_user_status ON applications (user_id, status);

CREATE TABLE application_events (
    id UUID NOT NULL, 
    application_id UUID NOT NULL, 
    event_type VARCHAR(32) NOT NULL, 
    from_status VARCHAR(24), 
    to_status VARCHAR(24), 
    actor VARCHAR(64) NOT NULL, 
    event_details JSONB NOT NULL, 
    event_timestamp TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE CASCADE
);

CREATE INDEX ix_application_events_application_id ON application_events (application_id);

CREATE TABLE automation_tasks (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    application_id UUID NOT NULL, 
    task_type VARCHAR(16) NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    idempotency_key VARCHAR(64) NOT NULL, 
    assigned_agent_id UUID, 
    lease_expires_at TIMESTAMP WITH TIME ZONE, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    retry_count INTEGER NOT NULL, 
    max_retries INTEGER NOT NULL, 
    last_error TEXT, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE CASCADE, 
    FOREIGN KEY(assigned_agent_id) REFERENCES desktop_agents (id) ON DELETE SET NULL, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (idempotency_key)
);

CREATE INDEX ix_automation_tasks_application_id ON automation_tasks (application_id);

CREATE INDEX ix_tasks_user_status ON automation_tasks (user_id, status);

ALTER TABLE job_preferences ADD COLUMN automation_enabled BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE job_preferences ADD COLUMN auto_queue BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE job_preferences ADD COLUMN submit_mode VARCHAR(16) DEFAULT 'review' NOT NULL;

ALTER TABLE job_preferences ADD COLUMN daily_limit INTEGER DEFAULT '30' NOT NULL;

UPDATE alembic_version SET version_num='0006' WHERE alembic_version.version_num = '0005';



-- Owners can read their own rows via the Data API; writes go through the backend.
-- desktop_agents holds token hashes: no Data API access at all (RLS on, no policy).
alter table public.applications enable row level security;
alter table public.application_events enable row level security;
alter table public.automation_tasks enable row level security;
alter table public.desktop_agents enable row level security;
create policy "read own applications" on public.applications
  for select using (user_id = (select auth.uid()));
create policy "read own application events" on public.application_events
  for select using (exists (select 1 from public.applications a
                            where a.id = application_events.application_id and a.user_id = (select auth.uid())));
create policy "read own tasks" on public.automation_tasks
  for select using (user_id = (select auth.uid()));
