import Link from "next/link";
import { Suspense } from "react";
import { capitalize, portalName } from "@/lib/portal-name";
import { createClient } from "@/lib/supabase/server";
import { JOB_LIST_COLUMNS, type ApplyStatus, type Job } from "@/lib/types";
import { DecisionButtons, DecisionSummary, RetryButton } from "./job-actions";

const PAGE_SIZE = 50;
const TABS: { key: ApplyStatus; label: string }[] = [
  { key: "pending", label: "⚡ To review" },
  { key: "not_applied", label: "✕ Not applied" },
  { key: "applied", label: "✓ Applied" },
];

type Search = { tab?: string; q?: string; page?: string; day?: string };

export default function DashboardPage(props: PageProps<"/">) {
  return (
    <div className="space-y-6">
      <div className="card p-6">
        <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Dashboard</p>
        <h1 className="mt-1 text-2xl font-semibold">Today&apos;s jobs</h1>
        <p className="mt-1 text-sm text-slate-500">
          Open the job link, download the tailored resume, apply, then come back and mark Yes or No.
        </p>
      </div>
      <Suspense fallback={<div className="card h-96 animate-pulse" />}>
        <Dashboard searchParams={props.searchParams as Promise<Search>} />
      </Suspense>
    </div>
  );
}

function formatPushed(iso: string, timeZone: string) {
  return new Intl.DateTimeFormat("en-US", {
    timeZone, month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(new Date(iso));
}

function todayIn(timeZone: string) {
  return new Intl.DateTimeFormat("en-CA", { timeZone }).format(new Date()); // YYYY-MM-DD
}

/** Strip characters that have meaning in PostgREST filter syntax. */
function cleanSearch(q: string) {
  return q.replace(/[,()*%\\]/g, " ").trim().slice(0, 80);
}

async function Dashboard({ searchParams }: { searchParams: Promise<Search> }) {
  const sp = await searchParams;
  const tab: ApplyStatus = TABS.some((t) => t.key === sp.tab) ? (sp.tab as ApplyStatus) : "pending";
  const q = cleanSearch(sp.q ?? "");
  const page = Math.max(1, Number.parseInt(sp.page ?? "1", 10) || 1);

  const supabase = await createClient();
  const { data: profile } = await supabase.from("profiles").select("timezone, updated_at").maybeSingle();
  const profileUpdatedAt = profile?.updated_at ?? null;
  const tz = profile?.timezone || "America/New_York";
  const day = /^\d{4}-\d{2}-\d{2}$/.test(sp.day ?? "") ? sp.day! : todayIn(tz);

  const countFor = (status: ApplyStatus) =>
    supabase.from("jobs").select("id", { count: "exact", head: true }).eq("apply_status", status);

  let list = supabase
    .from("jobs")
    .select(JOB_LIST_COLUMNS, { count: "exact" })
    .eq("apply_status", tab)
    .order(tab === "pending" ? "pushed_at" : "decided_at", { ascending: false })
    .range((page - 1) * PAGE_SIZE, page * PAGE_SIZE - 1);
  if (q) list = list.or(`company.ilike.%${q}%,work_location.ilike.%${q}%,category.ilike.%${q}%`);

  const [stats, pendingCount, notAppliedCount, appliedCount, jobsRes, accountRes] = await Promise.all([
    supabase.rpc("dashboard_stats", { p_day: day }).single<{ pushed: number; applied: number; not_applied: number; pending: number }>(),
    countFor("pending"),
    countFor("not_applied"),
    countFor("applied"),
    list,
    supabase.from("source_accounts").select("is_active, last_checked_at, last_scraped_at, last_error, jobs_waiting").maybeSingle(),
  ]);
  const account = accountRes.data as Account;

  const counts: Record<ApplyStatus, number> = {
    pending: pendingCount.count ?? 0,
    not_applied: notAppliedCount.count ?? 0,
    applied: appliedCount.count ?? 0,
  };
  const jobs = (jobsRes.data ?? []) as Job[];
  const total = jobsRes.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const s = stats.data ?? { pushed: 0, applied: 0, not_applied: 0, pending: 0 };
  const isToday = day === todayIn(tz);

  const href = (over: Partial<Search>) => {
    const p = new URLSearchParams();
    const merged = { tab, q: sp.q ?? "", day: sp.day ?? "", page: "1", ...over };
    Object.entries(merged).forEach(([k, v]) => v && !(k === "page" && v === "1") && !(k === "tab" && v === "pending") && p.set(k, v));
    const qs = p.toString();
    return qs ? `/?${qs}` : "/";
  };

  return (
    <div className="space-y-6">
      <ScraperBanner account={account} tz={tz} />

      {/* Stat cards for one day */}
      <div>
        <form className="mb-3 flex items-center gap-2 text-sm text-slate-600">
          <input type="hidden" name="tab" value={tab} />
          <span>Showing</span>
          <input type="date" name="day" defaultValue={day} className="input w-auto py-1" />
          <button className="btn-secondary py-1" type="submit">Go</button>
          {!isToday ? <Link href={href({ day: "" })} className="text-blue-700 hover:underline">Back to today</Link> : null}
        </form>
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {[
            { label: isToday ? "Pushed today" : "Pushed", value: s.pushed, tone: "text-slate-900" },
            { label: "Applied", value: s.applied, tone: "text-green-700" },
            { label: "Not applied", value: s.not_applied, tone: "text-red-600" },
            { label: "Still to review", value: s.pending, tone: "text-amber-600" },
          ].map((c) => (
            <div key={c.label} className="card p-5">
              <div className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{c.label}</div>
              <div className={`mt-1 text-3xl font-semibold ${c.tone}`}>{c.value}</div>
            </div>
          ))}
        </div>
        <ScraperStatus account={account} tz={tz} />
      </div>

      {/* Tabs + table */}
      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 p-4">
          {TABS.map((t) => (
            <Link
              key={t.key}
              href={href({ tab: t.key, page: "1" })}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium ${
                t.key === tab ? "bg-blue-50 text-blue-800" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {t.label} ({counts[t.key]})
            </Link>
          ))}
          <form className="ml-auto">
            <input type="hidden" name="tab" value={tab} />
            {sp.day ? <input type="hidden" name="day" value={sp.day} /> : null}
            <input name="q" defaultValue={sp.q ?? ""} placeholder="Search company, location, category…" className="input w-72" />
          </form>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3">Company / job link</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Work location</th>
                <th className="px-4 py-3">Pushed at</th>
                <th className="px-4 py-3">Resume</th>
                <th className="px-4 py-3">Applied?</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {jobs.map((job) => (
                <tr key={job.id} className="hover:bg-slate-50/60">
                  <td className="px-4 py-3">
                    <a href={job.job_url} target="_blank" rel="noopener noreferrer" className="font-medium text-slate-900 hover:text-blue-700 hover:underline">
                      {job.company || "Open job"} ↗
                    </a>
                    {job.job_title ? <div className="text-xs text-slate-500">{job.job_title}</div> : null}
                  </td>
                  <td className="px-4 py-3">
                    {job.category ? <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600">{job.category}</span> : "—"}
                  </td>
                  <td className="px-4 py-3 text-slate-600">{job.work_location || "—"}</td>
                  <td className="px-4 py-3 whitespace-nowrap text-slate-600">{formatPushed(job.pushed_at, tz)}</td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <ResumeCell job={job} profileUpdatedAt={profileUpdatedAt} />
                  </td>
                  <td className="px-4 py-3">
                    {job.apply_status === "pending" ? (
                      <DecisionButtons jobId={job.id} company={job.company} />
                    ) : (
                      <DecisionSummary jobId={job.id} status={job.apply_status} reason={job.not_applied_reason} />
                    )}
                  </td>
                </tr>
              ))}
              {jobs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-12 text-center text-slate-500">
                    {q ? "No jobs match your search." : tab === "pending" ? "Nothing to review right now." : "No jobs here yet."}
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>

        {pages > 1 ? (
          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-sm text-slate-600">
            <span>Page {page} of {pages} · {total} jobs</span>
            <div className="flex gap-2">
              {page > 1 ? <Link className="btn-secondary py-1" href={href({ page: String(page - 1) })}>Previous</Link> : null}
              {page < pages ? <Link className="btn-secondary py-1" href={href({ page: String(page + 1) })}>Next</Link> : null}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}

type Account = {
  is_active: boolean;
  last_checked_at: string | null;
  last_scraped_at: string | null;
  last_error: string | null;
  jobs_waiting: number;
} | null;

/** Red banner when the last check of the job portal failed; a nudge when no portal is connected. */
function ScraperBanner({ account, tz }: { account: Account; tz: string }) {
  if (!account) {
    return (
      <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
        Connect your {portalName().short} account in <Link href="/settings" className="font-semibold underline">Settings</Link> to start receiving jobs.
      </div>
    );
  }
  if (!account.last_error) return null;
  const login = /login failed/i.test(account.last_error);
  const portal = portalName();
  return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
      <p className="font-semibold">
        {login ? `Couldn't log in to ${portal.the}` : `The last check of ${portal.the} failed`}
        {account.last_checked_at ? ` (${formatPushed(account.last_checked_at, tz)})` : ""}
      </p>
      <p className="mt-0.5">
        {login ? (
          <>Check your {portal.short} username and password in <Link href="/settings" className="font-semibold underline">Settings</Link>. </>
        ) : (
          "It will try again on the next scheduled check. "
        )}
        {account.last_scraped_at ? `Last successful check: ${formatPushed(account.last_scraped_at, tz)}.` : ""}
      </p>
      <p className="mt-1 text-xs text-red-700/80">{account.last_error}</p>
    </div>
  );
}

function ScraperStatus({ account, tz }: { account: Account; tz: string }) {
  if (!account) return null;
  const portal = portalName();
  const parts = [
    account.last_checked_at
      ? `Last checked ${portal.the}: ${formatPushed(account.last_checked_at, tz)}`
      : `${capitalize(portal.the)} hasn't been checked yet`,
    !account.is_active ? "checks paused" : null,
    account.jobs_waiting > 0
      ? `${account.jobs_waiting} job${account.jobs_waiting === 1 ? "" : "s"} waiting for ${portal.the} to finish the resume`
      : null,
  ].filter(Boolean);
  return <p className="mt-2 text-xs text-slate-500">{parts.join(" · ")}</p>;
}

function ResumeCell({ job, profileUpdatedAt }: { job: Job; profileUpdatedAt: string | null }) {
  if (job.files_removed_at) {
    // Retention cleanup (7 days after "Not applied", 90 after "Applied"). After Undo it can be rebuilt.
    return job.apply_status === "pending" ? (
      <span className="text-xs">
        <span className="mr-2 text-slate-500">Resume removed</span>
        <RetryButton jobId={job.id} label="Rebuild" />
      </span>
    ) : (
      <span className="text-xs text-slate-400" title="Resumes are removed 7 days after Not applied and 90 days after Applied, to save storage.">
        Removed {job.apply_status === "applied" ? "after 90 days" : "after 7 days"}
      </span>
    );
  }
  if (job.resume_pdf_path) {
    const base = `/api/jobs/${job.id}/resume`;
    const stale =
      job.apply_status === "pending" && profileUpdatedAt && job.rendered_at && new Date(job.rendered_at) < new Date(profileUpdatedAt);
    return (
      <span className="font-medium">
        <span className="space-x-3">
          <a href={base} target="_blank" rel="noopener noreferrer" className="text-blue-700 hover:underline">View</a>
          <a href={`${base}?download=1`} className="text-blue-700 hover:underline">Download</a>
        </span>
        {stale ? (
          <span className="ml-2 text-xs font-normal text-amber-700" title="Your profile changed. A refreshed PDF is on its way.">
            updating…
          </span>
        ) : null}
      </span>
    );
  }
  if (job.processing_status === "ready" && job.render_error) {
    return (
      <span className="rounded-full bg-red-50 px-2 py-1 text-xs font-semibold text-red-700" title={job.render_error}>
        PDF build failed
      </span>
    );
  }
  if (job.processing_status === "failed") {
    return (
      <span className="text-xs">
        <span className="mr-2 rounded-full bg-red-50 px-2 py-1 font-semibold text-red-700" title={job.processing_error ?? ""}>Failed</span>
        <RetryButton jobId={job.id} />
      </span>
    );
  }
  return <span className="rounded-full bg-amber-50 px-2 py-1 text-xs font-semibold text-amber-700">Preparing…</span>;
}
