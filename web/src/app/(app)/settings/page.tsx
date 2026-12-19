import { Suspense } from "react";
import { createClient } from "@/lib/supabase/server";
import { ConnectionForm } from "./connection-form";

export default function SettingsPage() {
  return (
    <div className="max-w-4xl space-y-6">
      <div className="card p-6">
        <h1 className="text-2xl font-semibold">Settings</h1>
        <p className="mt-1 text-sm text-slate-500">
          Connect the job portal you receive jobs from. New jobs and resumes are fetched from it automatically each morning.
        </p>
      </div>
      <Suspense fallback={<div className="card h-72 animate-pulse" />}>
        <SettingsContent />
      </Suspense>
    </div>
  );
}

async function SettingsContent() {
  const supabase = await createClient();
  const [{ data: account }, { data: runs }, { data: profile }] = await Promise.all([
    supabase.from("source_accounts").select("portal_url, portal_username, is_active, last_scraped_at, last_error").maybeSingle(),
    supabase.from("scrape_runs").select("id, started_at, finished_at, ok, jobs_seen, jobs_new, jobs_failed, log").order("started_at", { ascending: false }).limit(10),
    supabase.from("profiles").select("timezone").maybeSingle(),
  ]);
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone: profile?.timezone || "America/New_York", dateStyle: "medium", timeStyle: "short",
  });

  return (
    <>
      <section className="card space-y-4 p-6">
        <div>
          <h2 className="text-lg font-semibold">Job portal connection</h2>
          <p className="text-sm text-slate-500">
            {account
              ? account.last_scraped_at
                ? `Last checked ${fmt.format(new Date(account.last_scraped_at))}.`
                : "Connected. It will be checked on the next scheduled run."
              : "Not connected yet."}
          </p>
          {account?.last_error ? <p className="mt-2 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">Last error: {account.last_error}</p> : null}
        </div>
        <ConnectionForm account={account ? { portal_url: account.portal_url, portal_username: account.portal_username, is_active: account.is_active } : null} />
        <p className="text-xs text-slate-500">The password is encrypted before it is stored and is never shown again.</p>
      </section>

      <section className="card p-6">
        <h2 className="mb-3 text-lg font-semibold">Recent fetch runs</h2>
        {runs?.length ? (
          <table className="w-full text-sm">
            <thead className="text-left text-xs font-semibold tracking-wide text-slate-500 uppercase">
              <tr><th className="py-2">Started</th><th>Result</th><th>Seen</th><th>New</th><th>Failed</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {runs.map((r) => (
                <tr key={r.id} title={r.log ?? ""}>
                  <td className="py-2">{fmt.format(new Date(r.started_at))}</td>
                  <td className={r.ok === false ? "text-red-600" : r.ok ? "text-green-700" : "text-slate-500"}>
                    {r.ok === false ? "Failed" : r.ok ? "OK" : "Running"}
                  </td>
                  <td>{r.jobs_seen}</td><td>{r.jobs_new}</td><td>{r.jobs_failed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="text-sm text-slate-500">No runs yet.</p>
        )}
      </section>
    </>
  );
}
