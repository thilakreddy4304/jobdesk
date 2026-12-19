-- Job portal clone: initial schema.
-- Run once in Supabase → SQL Editor (or `supabase db push`).

-- ───────────────────────── Enums ─────────────────────────
create type public.job_processing_status as enum ('pending', 'processing', 'ready', 'failed');
create type public.job_apply_status      as enum ('pending', 'applied', 'not_applied');

-- ───────────────────────── Profiles ─────────────────────────
-- work_history: [{ company, title_override, location, dates }]   (most recent first)
-- education:    [{ school, degree, location, dates }]
create table public.profiles (
  user_id       uuid primary key references auth.users (id) on delete cascade,
  full_name     text  not null default '',
  email         text  not null default '',
  phone         text  not null default '',
  location      text  not null default '',
  linkedin_url  text  not null default '',
  timezone      text  not null default 'America/New_York',
  work_history  jsonb not null default '[]'::jsonb check (jsonb_typeof(work_history) = 'array'),
  education     jsonb not null default '[]'::jsonb check (jsonb_typeof(education) = 'array'),
  updated_at    timestamptz not null default now()
);

-- ───────────────────────── Source portal accounts ─────────────────────────
-- Written only by the server (service role) so the password is always encrypted first.
create table public.source_accounts (
  user_id              uuid primary key references auth.users (id) on delete cascade,
  portal_url           text not null,
  portal_username      text not null,
  portal_password_enc  text not null,          -- AES-256-GCM, base64(iv || ciphertext || tag)
  is_active            boolean not null default true,
  last_scraped_at      timestamptz,
  last_error           text,
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now()
);

-- ───────────────────────── Jobs ─────────────────────────
create table public.jobs (
  id                    uuid primary key default gen_random_uuid(),
  user_id               uuid not null references auth.users (id) on delete cascade,
  source_job_id         text not null,                -- source portal resume id, e.g. "12345"
  company               text not null default '',
  job_title             text,
  category              text,
  job_url               text not null,
  work_location         text not null default '',
  pushed_at             timestamptz not null default now(),
  original_resume_path  text,                         -- storage: original-resumes/{user_id}/{id}.pdf
  resume_content        jsonb,                        -- AI output; see web/src/lib/types.ts ResumeContent
  processing_status     public.job_processing_status not null default 'pending',
  processing_error      text,
  processing_attempts   int not null default 0,
  apply_status          public.job_apply_status not null default 'pending',
  not_applied_reason    text,
  decided_at            timestamptz,
  created_at            timestamptz not null default now(),
  unique (user_id, source_job_id),
  -- "No" always needs a reason
  constraint not_applied_needs_reason check (
    apply_status <> 'not_applied' or length(trim(coalesce(not_applied_reason, ''))) > 0
  )
);

create index jobs_user_pushed_idx  on public.jobs (user_id, pushed_at desc);
create index jobs_user_status_idx  on public.jobs (user_id, apply_status, pushed_at desc);
create index jobs_processing_idx   on public.jobs (processing_status) where processing_status in ('pending', 'failed');

-- ───────────────────────── Scrape runs ─────────────────────────
create table public.scrape_runs (
  id           bigint generated always as identity primary key,
  user_id      uuid not null references auth.users (id) on delete cascade,
  started_at   timestamptz not null default now(),
  finished_at  timestamptz,
  jobs_seen    int not null default 0,
  jobs_new     int not null default 0,
  jobs_failed  int not null default 0,
  ok           boolean,
  log          text
);
create index scrape_runs_user_idx on public.scrape_runs (user_id, started_at desc);

-- ───────────────────────── updated_at triggers ─────────────────────────
create function public.touch_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.updated_at := now();
  return new;
end $$;

create trigger profiles_touch        before update on public.profiles        for each row execute function public.touch_updated_at();
create trigger source_accounts_touch before update on public.source_accounts for each row execute function public.touch_updated_at();

-- ───────────────────────── New user → empty profile ─────────────────────────
create function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles (user_id, email) values (new.id, coalesce(new.email, ''))
  on conflict (user_id) do nothing;
  return new;
end $$;

create trigger on_auth_user_created after insert on auth.users
for each row execute function public.handle_new_user();

-- ───────────────────────── Row Level Security ─────────────────────────
alter table public.profiles        enable row level security;
alter table public.source_accounts enable row level security;
alter table public.jobs            enable row level security;
alter table public.scrape_runs     enable row level security;

create policy "own profile: read"   on public.profiles for select to authenticated using (user_id = (select auth.uid()));
create policy "own profile: insert" on public.profiles for insert to authenticated with check (user_id = (select auth.uid()));
create policy "own profile: update" on public.profiles for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));

-- Users may see that an account is connected, but never the encrypted password column.
create policy "own source account: read" on public.source_accounts for select to authenticated using (user_id = (select auth.uid()));
revoke select on public.source_accounts from authenticated, anon;
grant select (user_id, portal_url, portal_username, is_active, last_scraped_at, last_error, created_at, updated_at)
  on public.source_accounts to authenticated;

create policy "own jobs: read"   on public.jobs for select to authenticated using (user_id = (select auth.uid()));
create policy "own jobs: update" on public.jobs for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
-- Users can only change the decision columns; everything else is written by the worker.
revoke update on public.jobs from authenticated, anon;
grant update (apply_status, not_applied_reason, decided_at) on public.jobs to authenticated;

create policy "own scrape runs: read" on public.scrape_runs for select to authenticated using (user_id = (select auth.uid()));

-- ───────────────────────── Functions used by the web app ─────────────────────────
-- Stat cards for one calendar day in the user's own timezone (default: today).
create function public.dashboard_stats(p_day date default null)
returns table (pushed bigint, applied bigint, not_applied bigint, pending bigint)
language sql stable security invoker set search_path = '' as $$
  with tz as (
    select coalesce((select p.timezone from public.profiles p where p.user_id = (select auth.uid())), 'America/New_York') as name
  )
  select count(*),
         count(*) filter (where j.apply_status = 'applied'),
         count(*) filter (where j.apply_status = 'not_applied'),
         count(*) filter (where j.apply_status = 'pending')
  from public.jobs j, tz
  where j.user_id = (select auth.uid())
    and (j.pushed_at at time zone tz.name)::date = coalesce(p_day, (now() at time zone tz.name)::date);
$$;

-- "Retry" button: put a failed job back in the worker's queue.
create function public.retry_job(p_job_id uuid) returns void
language sql security definer set search_path = '' as $$
  update public.jobs
     set processing_status = 'pending', processing_error = null, processing_attempts = 0
   where id = p_job_id and user_id = (select auth.uid()) and processing_status = 'failed';
$$;
revoke execute on function public.retry_job(uuid) from public, anon;
grant execute on function public.retry_job(uuid) to authenticated;

-- ───────────────────────── Storage: original PDFs ─────────────────────────
insert into storage.buckets (id, name, public) values ('original-resumes', 'original-resumes', false)
on conflict (id) do nothing;

create policy "own original resumes: read" on storage.objects for select to authenticated
  using (bucket_id = 'original-resumes' and (storage.foldername(name))[1] = (select auth.uid())::text);
