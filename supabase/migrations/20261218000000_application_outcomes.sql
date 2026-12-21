-- Generated from Alembic revision 0007 (alembic upgrade 0006:0007 --sql) + RLS.


-- Running upgrade 0006 -> 0007

CREATE TABLE application_outcomes (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    application_id UUID NOT NULL, 
    kind VARCHAR(24) NOT NULL, 
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    note VARCHAR(1000), 
    source VARCHAR(16) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_application_outcomes_application_id ON application_outcomes (application_id);

CREATE INDEX ix_outcomes_user_kind ON application_outcomes (user_id, kind);

UPDATE alembic_version SET version_num='0007' WHERE alembic_version.version_num = '0006';




-- Owners can read their own rows via the Data API; writes go through the backend.
alter table public.application_outcomes enable row level security;
create policy "read own outcomes" on public.application_outcomes
  for select using (user_id = (select auth.uid()));
