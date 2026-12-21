-- Files of deleted users (see docs/DECISIONS.md 10.6).
--   Deleting a user in Supabase already deletes all of their database rows (on delete cascade), but not
--   their files in Storage. The worker finds Storage folders whose user no longer exists, records them
--   here, and deletes the files 30 days after it first noticed them: a grace period in case a user was
--   deleted by mistake (their PDFs can be downloaded from Storage until then).

create table if not exists public.deleted_users (
  user_id           uuid primary key,              -- no foreign key: the auth user is already gone
  noticed_at        timestamptz not null default now(),
  files_removed_at  timestamptz                    -- NULL = files still in Storage
);

-- Only the worker (service role) uses this table; signed-in users and visitors can't see it.
alter table public.deleted_users enable row level security;
revoke all on public.deleted_users from public, anon, authenticated;
grant select, insert, update on public.deleted_users to service_role;
