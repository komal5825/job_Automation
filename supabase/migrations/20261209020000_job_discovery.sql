-- Generated from Alembic revision 0003 (alembic upgrade 0002:0003 --sql) + RLS.

-- Running upgrade 0002 -> 0003

CREATE TABLE jobs (
    id UUID NOT NULL, 
    source VARCHAR(32) NOT NULL, 
    source_board VARCHAR(100) NOT NULL, 
    external_job_id VARCHAR(100) NOT NULL, 
    company_name VARCHAR(200) NOT NULL, 
    job_title VARCHAR(300) NOT NULL, 
    job_description TEXT NOT NULL, 
    job_url VARCHAR(1000) NOT NULL, 
    apply_url VARCHAR(1000), 
    location VARCHAR(300), 
    work_mode VARCHAR(16), 
    employment_type VARCHAR(64), 
    department VARCHAR(200), 
    posted_at TIMESTAMP WITH TIME ZONE, 
    source_updated_at TIMESTAMP WITH TIME ZONE, 
    dedupe_key VARCHAR(40) NOT NULL, 
    discovered_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    is_active BOOLEAN NOT NULL, 
    closed_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    UNIQUE (source, external_job_id)
);

CREATE INDEX ix_jobs_dedupe_key ON jobs (dedupe_key);

CREATE INDEX ix_jobs_source_board ON jobs (source_board);

CREATE TABLE discovery_runs (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    trigger VARCHAR(16) NOT NULL, 
    slot VARCHAR(32), 
    status VARCHAR(16) NOT NULL, 
    stats JSONB NOT NULL, 
    errors JSONB NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id, slot)
);

CREATE INDEX ix_discovery_runs_user_id ON discovery_runs (user_id);

CREATE TABLE job_preferences (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    preferred_titles JSONB NOT NULL, 
    locations JSONB NOT NULL, 
    work_modes JSONB NOT NULL, 
    employment_types JSONB NOT NULL, 
    experience_range JSONB NOT NULL, 
    salary_range JSONB NOT NULL, 
    required_skills JSONB NOT NULL, 
    included_companies JSONB NOT NULL, 
    excluded_companies JSONB NOT NULL, 
    max_age_days INTEGER NOT NULL, 
    discovery_enabled BOOLEAN NOT NULL, 
    discovery_times JSONB NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id)
);

CREATE TABLE job_sources (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    provider VARCHAR(32) NOT NULL, 
    board_token VARCHAR(100) NOT NULL, 
    company_name VARCHAR(200) NOT NULL, 
    region VARCHAR(8) NOT NULL, 
    enabled BOOLEAN NOT NULL, 
    last_fetched_at TIMESTAMP WITH TIME ZONE, 
    last_error VARCHAR(500), 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id, provider, board_token)
);

CREATE INDEX ix_job_sources_user_id ON job_sources (user_id);

CREATE TABLE user_jobs (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    job_id UUID NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    filter_reasons JSONB NOT NULL, 
    duplicate_of_job_id UUID, 
    run_id UUID, 
    discovered_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    status_changed_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(duplicate_of_job_id) REFERENCES jobs (id) ON DELETE SET NULL, 
    FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE CASCADE, 
    FOREIGN KEY(run_id) REFERENCES discovery_runs (id) ON DELETE SET NULL, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id, job_id)
);

CREATE INDEX ix_user_jobs_job_id ON user_jobs (job_id);

CREATE INDEX ix_user_jobs_user_status ON user_jobs (user_id, status);

UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002';



-- RLS: owner can read their rows via the Data API; writes go through the backend.
alter table public.job_preferences enable row level security;
alter table public.job_sources enable row level security;
alter table public.discovery_runs enable row level security;
alter table public.user_jobs enable row level security;
alter table public.jobs enable row level security;

create policy "own preferences" on public.job_preferences
  for all using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "own sources" on public.job_sources
  for all using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "read own runs" on public.discovery_runs
  for select using (user_id = (select auth.uid()));
create policy "read own user_jobs" on public.user_jobs
  for select using (user_id = (select auth.uid()));
-- Jobs are shared; a user sees only jobs linked to them.
create policy "read linked jobs" on public.jobs
  for select using (exists (select 1 from public.user_jobs uj
                            where uj.job_id = jobs.id and uj.user_id = (select auth.uid())));
