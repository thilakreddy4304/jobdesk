-- Explicit table privileges. Newer Supabase projects do not grant the API roles access to new
-- tables automatically, so every role gets exactly what it needs here. RLS policies (0001) still
-- decide which rows a signed-in user can see.

grant usage on schema public to anon, authenticated, service_role;

-- Server-side code (web server actions, scraper worker): full access, bypasses RLS.
grant select, insert, update, delete on public.profiles, public.source_accounts, public.jobs, public.scrape_runs to service_role;
grant usage, select on all sequences in schema public to service_role;

-- Signed-in users.
grant select, insert, update on public.profiles to authenticated;
grant select (user_id, portal_url, portal_username, is_active, last_scraped_at, last_error, created_at, updated_at)
  on public.source_accounts to authenticated;                                  -- never portal_password_enc
grant select on public.jobs to authenticated;
grant update (apply_status, not_applied_reason, decided_at) on public.jobs to authenticated;
grant select on public.scrape_runs to authenticated;

-- Signed-out visitors: nothing.
revoke all on public.profiles, public.source_accounts, public.jobs, public.scrape_runs from anon;

revoke execute on function public.dashboard_stats(date) from public, anon;
grant execute on function public.dashboard_stats(date) to authenticated;
