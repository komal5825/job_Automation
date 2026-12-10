-- Generated from Alembic revision 0005 (alembic upgrade 0004:0005 --sql) + RLS.

-- Running upgrade 0004 -> 0005

CREATE TABLE tailored_resumes (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    job_id UUID NOT NULL, 
    source_resume_id UUID, 
    match_id UUID, 
    profile_version INTEGER NOT NULL, 
    generated_content JSONB NOT NULL, 
    changes JSONB NOT NULL, 
    warnings JSONB NOT NULL, 
    generation_version VARCHAR(64) NOT NULL, 
    docx_location VARCHAR(500) NOT NULL, 
    pdf_location VARCHAR(500) NOT NULL, 
    reports JSONB NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE CASCADE, 
    FOREIGN KEY(match_id) REFERENCES job_matches (id) ON DELETE SET NULL, 
    FOREIGN KEY(source_resume_id) REFERENCES resumes (id) ON DELETE SET NULL, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_tailored_user_job ON tailored_resumes (user_id, job_id, created_at);

UPDATE alembic_version SET version_num='0005' WHERE alembic_version.version_num = '0004';



alter table public.tailored_resumes enable row level security;
create policy "read own tailored resumes" on public.tailored_resumes
  for select using (user_id = (select auth.uid()));
