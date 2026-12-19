-- Scraper status for the dashboard, and duplicate detection by job URL.

-- Normalized job URL (lowercase host, no tracking parameters, no trailing slash). The worker treats two
-- jobs with the same key as the same job and keeps the first one. Filled in by the worker.
alter table public.jobs add column if not exists job_url_key text;
create index if not exists jobs_user_url_key_idx on public.jobs (user_id, job_url_key);

-- What the latest check saw, shown on the dashboard.
alter table public.source_accounts
  add column if not exists last_checked_at timestamptz,          -- last attempt, successful or not
  add column if not exists jobs_waiting   int not null default 0; -- jobs on the portal still waiting for their resume

alter table public.scrape_runs add column if not exists jobs_waiting int not null default 0;

-- Signed-in users may read the new status columns of their own row (column grants, see 0002).
grant select (last_checked_at, jobs_waiting) on public.source_accounts to authenticated;

-- Checks run every 5 minutes, so old run logs pile up; the worker deletes runs older than 14 days.
create index if not exists scrape_runs_started_idx on public.scrape_runs (started_at);
