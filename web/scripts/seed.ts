/**
 * Local test data: inserts sample jobs for one user (fictional companies, example.com links).
 *   npx tsx --tsconfig tsconfig.json scripts/seed.ts you@example.com          # add sample jobs
 *   npx tsx --tsconfig tsconfig.json scripts/seed.ts you@example.com --clear  # remove them again
 * Sample rows use source_job_id "seed-*" so they never collide with real scraped jobs.
 */
import { createClient } from "@supabase/supabase-js";
import { SAMPLE_CONTENT } from "./sample-content";

process.loadEnvFile(".env");
const [email, flag] = process.argv.slice(2);
if (!email) {
  console.error("Usage: scripts/seed.ts <user email> [--clear]");
  process.exit(1);
}

const admin = createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.SUPABASE_SERVICE_ROLE_KEY!, {
  auth: { persistSession: false },
});

async function main() {
  const { data: users, error } = await admin.auth.admin.listUsers({ perPage: 1000 });
  if (error) throw error;
  const user = users.users.find((u) => u.email?.toLowerCase() === email.toLowerCase());
  if (!user) throw new Error(`No account for ${email}. Sign up in the app first.`);

  const del = await admin.from("jobs").delete().eq("user_id", user.id).like("source_job_id", "seed-%");
  if (del.error) throw del.error;
  if (flag === "--clear") {
    console.log("Removed sample jobs.");
    return;
  }

  const hoursAgo = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
  const companies = [
    ["Northwind Traders", "Data", "Dallas, TX"],
    ["Contoso Health", "Data", "Sacramento, CA"],
    ["Fabrikam Energy", "Data", "Houston, TX"],
    ["Tailspin Logistics", "Analytics", "Atlanta, GA"],
    ["Wide World Importers", "Data", "Austin, TX"],
    ["Litware Financial", "BI", "Charlotte, NC"],
    ["Adventure Works", "Data", "Denver, CO"],
    ["Proseware Labs", "Analytics", "Remote"],
    ["Coho Retail", "Data", "Chicago, IL"],
    ["Woodgrove Bank", "BI", "New York, NY"],
  ];
  const rows = companies.map(([company, category, work_location], i) => {
    const base = {
      user_id: user.id,
      source_job_id: `seed-${i + 1}`,
      company, category, work_location,
      job_url: `https://example.com/jobs/${i + 1}`,
      pushed_at: hoursAgo(i < 6 ? i * 0.01 : 24 + i), // "today" jobs within the last minute, so tests pass right after midnight too
      resume_content: SAMPLE_CONTENT,
      processing_status: "ready",
      apply_status: "pending",
    } as Record<string, unknown>;
    if (i === 4) Object.assign(base, { processing_status: "pending", resume_content: null });
    if (i === 5) Object.assign(base, { processing_status: "failed", resume_content: null, processing_error: "Sample failure" });
    if (i === 6) Object.assign(base, { apply_status: "applied", decided_at: hoursAgo(20) });
    if (i === 7) Object.assign(base, { apply_status: "not_applied", not_applied_reason: "Location mismatch", decided_at: hoursAgo(19) });
    return base;
  });

  const ins = await admin.from("jobs").insert(rows);
  if (ins.error) throw ins.error;
  console.log(`Inserted ${rows.length} sample jobs for ${email}.`);
}

main().catch((e) => {
  console.error(e.message ?? e);
  process.exit(1);
});
