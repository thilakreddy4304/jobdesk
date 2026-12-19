-- Storage retention (see docs/DECISIONS.md, "Storage and retention").
--   * Original portal PDFs are stored only while a job's rewrite is failing (the worker deletes them on success).
--   * The worker removes the built PDF and rewritten text 7 days after "Not applied" and 90 days after
--     "Applied". The job row stays (company, URL, dates, reason), so counts and history are unchanged.

-- When the worker removed a job's files. NULL = files still there (or never built).
alter table public.jobs add column if not exists files_removed_at timestamptz;

-- Finds decided jobs whose files are due for removal.
create index if not exists jobs_cleanup_idx on public.jobs (apply_status, decided_at) where files_removed_at is null;

-- "Retry" now also rebuilds a resume whose files were removed, once the job is back in "To review"
-- (Undo). The worker downloads the original from the portal again.
create or replace function public.retry_job(p_job_id uuid) returns void
language sql security definer set search_path = '' as $$
  update public.jobs
     set processing_status = 'pending', processing_error = null, processing_attempts = 0, files_removed_at = null
   where id = p_job_id and user_id = (select auth.uid())
     and (processing_status = 'failed' or (files_removed_at is not null and apply_status = 'pending'));
$$;
revoke execute on function public.retry_job(uuid) from public, anon;
grant execute on function public.retry_job(uuid) to authenticated;
