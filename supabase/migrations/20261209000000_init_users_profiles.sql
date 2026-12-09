-- Generated from Alembic revision 0001 (alembic upgrade head --sql) + supabase/rls.sql.
-- Apply with: supabase db push. Records alembic_version so 'alembic upgrade head' stays in sync.


CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE users (
    id UUID NOT NULL, 
    email VARCHAR(320), 
    timezone VARCHAR(64) DEFAULT 'Asia/Kolkata' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id)
);

CREATE TABLE candidate_profiles (
    id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    full_name VARCHAR(200), 
    contact_details JSONB NOT NULL, 
    location VARCHAR(200), 
    preferred_locations JSONB NOT NULL, 
    experience_summary VARCHAR(4000), 
    education JSONB NOT NULL, 
    experience JSONB NOT NULL, 
    skills JSONB NOT NULL, 
    projects JSONB NOT NULL, 
    certifications JSONB NOT NULL, 
    links JSONB NOT NULL, 
    work_authorization JSONB NOT NULL, 
    field_sources JSONB NOT NULL, 
    is_approved BOOLEAN DEFAULT false NOT NULL, 
    profile_version INTEGER DEFAULT '1' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX ix_candidate_profiles_user_id ON candidate_profiles (user_id);

CREATE TABLE candidate_profile_versions (
    id UUID NOT NULL, 
    profile_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    version INTEGER NOT NULL, 
    snapshot JSONB NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (profile_id, version), 
    FOREIGN KEY(profile_id) REFERENCES candidate_profiles (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_candidate_profile_versions_profile_id ON candidate_profile_versions (profile_id);

CREATE INDEX ix_candidate_profile_versions_user_id ON candidate_profile_versions (user_id);

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;



-- Run in Supabase SQL editor AFTER `alembic upgrade head`.
-- The FastAPI backend connects as the postgres role and enforces user isolation itself.
-- RLS is defence in depth: it blocks direct access through Supabase's Data API
-- with the publishable key, so a user can only ever read their own rows.

alter table public.users enable row level security;
alter table public.candidate_profiles enable row level security;
alter table public.candidate_profile_versions enable row level security;

create policy "own user row" on public.users
  for all using (id = (select auth.uid())) with check (id = (select auth.uid()));

create policy "own profile" on public.candidate_profiles
  for all using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));

-- Versions are an immutable audit trail: readable by owner, writable only by the backend.
create policy "read own profile versions" on public.candidate_profile_versions
  for select using (user_id = (select auth.uid()));

-- Tie app users to Supabase auth users; deleting the auth user deletes all their data (PRD 13.3).
alter table public.users
  add constraint users_auth_fk foreign key (id) references auth.users (id) on delete cascade;
