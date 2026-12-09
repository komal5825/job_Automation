-- Generated from Alembic revision 0002 (alembic upgrade 0001:0002 --sql) + RLS.


-- Running upgrade 0001 -> 0002

CREATE TABLE resumes (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    file_name VARCHAR(255) NOT NULL, 
    storage_location VARCHAR(500) NOT NULL, 
    file_type VARCHAR(8) NOT NULL, 
    size_bytes INTEGER NOT NULL, 
    sha256 VARCHAR(64) NOT NULL, 
    is_master BOOLEAN DEFAULT false NOT NULL, 
    parsed_text TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_resumes_user_id ON resumes (user_id);

CREATE UNIQUE INDEX uq_resumes_one_master ON resumes (user_id) WHERE is_master;

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';



alter table public.resumes enable row level security;
-- Owner may read metadata directly; writes go through the backend (which validates files).
create policy "read own resumes" on public.resumes
  for select using (user_id = (select auth.uid()));

-- Not user data; keep it out of the public Data API.
alter table public.alembic_version enable row level security;
