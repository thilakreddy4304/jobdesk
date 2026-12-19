-- Resumes are now compiled from the Overleaf (LaTeX) template by the worker and stored as PDFs.

-- ───────────── Job PDFs ─────────────
alter table public.jobs
  add column resume_pdf_path text,          -- storage: resumes/{user_id}/{job_id}.pdf
  add column rendered_at     timestamptz,   -- when that PDF was built; older than profiles.updated_at = stale
  add column render_error    text;

-- ───────────── Profile preview PDF ─────────────
alter table public.profiles
  add column preview_pdf_path    text,      -- storage: resumes/{user_id}/preview.pdf
  add column preview_rendered_at timestamptz;

-- updated_at must change only when resume-relevant details change, not when the worker records a preview.
create or replace function public.touch_profile_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
  if (new.full_name, new.email, new.phone, new.location, new.linkedin_url, new.work_history, new.education)
     is distinct from
     (old.full_name, old.email, old.phone, old.location, old.linkedin_url, old.work_history, old.education) then
    new.updated_at := now();
  else
    new.updated_at := old.updated_at;
  end if;
  return new;
end $$;

drop trigger profiles_touch on public.profiles;
create trigger profiles_touch before update on public.profiles
for each row execute function public.touch_profile_updated_at();

-- Users may edit only their own details; preview_* and updated_at are maintained by the worker/trigger.
revoke update on public.profiles from authenticated;
grant update (full_name, email, phone, location, linkedin_url, timezone, work_history, education)
  on public.profiles to authenticated;

-- ───────────── Storage: compiled resumes ─────────────
insert into storage.buckets (id, name, public, allowed_mime_types)
values ('resumes', 'resumes', false, array['application/pdf'])
on conflict (id) do nothing;

create policy "own resumes: read" on storage.objects for select to authenticated
  using (bucket_id = 'resumes' and (storage.foldername(name))[1] = (select auth.uid())::text);
