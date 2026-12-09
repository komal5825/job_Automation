-- Generated from Alembic revision 0004 (alembic upgrade 0003:0004 --sql) + RLS.

-- Running upgrade 0003 -> 0004

CREATE TABLE job_matches (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    job_id UUID NOT NULL, 
    profile_version INTEGER NOT NULL, 
    match_score INTEGER NOT NULL, 
    threshold INTEGER NOT NULL, 
    score_breakdown JSONB NOT NULL, 
    eligibility_result VARCHAR(16) NOT NULL, 
    gates JSONB NOT NULL, 
    matching_skills JSONB NOT NULL, 
    missing_requirements JSONB NOT NULL, 
    explanation JSONB NOT NULL, 
    jd_summary JSONB NOT NULL, 
    model_version VARCHAR(64) NOT NULL, 
    user_decision VARCHAR(16), 
    user_feedback VARCHAR(16), 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_job_matches_user_job ON job_matches (user_id, job_id, created_at);

ALTER TABLE job_preferences ADD COLUMN match_threshold INTEGER DEFAULT '70' NOT NULL;

UPDATE alembic_version SET version_num='0004' WHERE alembic_version.version_num = '0003';



alter table public.job_matches enable row level security;
create policy "read own matches" on public.job_matches
  for select using (user_id = (select auth.uid()));
