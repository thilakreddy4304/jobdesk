/**
 * Security check for the database rules. Creates two temporary users, checks what each can and
 * cannot do, then deletes them.   npx tsx --tsconfig tsconfig.json scripts/rls-check.ts
 */
import { createClient } from "@supabase/supabase-js";

process.loadEnvFile(".env");
const URL = process.env.NEXT_PUBLIC_SUPABASE_URL!;
const admin = createClient(URL, process.env.SUPABASE_SERVICE_ROLE_KEY!, { auth: { persistSession: false } });

let failures = 0;
function check(name: string, ok: boolean, detail = "") {
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail && !ok ? `  (${detail})` : ""}`);
  if (!ok) failures++;
}

async function makeUser(tag: string) {
  const email = `rls-check-${tag}-${Date.now()}@example.com`;
  const password = `Pw-${crypto.randomUUID()}`;
  const { data, error } = await admin.auth.admin.createUser({ email, password, email_confirm: true });
  if (error) throw error;
  const client = createClient(URL, process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!, { auth: { persistSession: false } });
  const signIn = await client.auth.signInWithPassword({ email, password });
  if (signIn.error) throw signIn.error;
  return { id: data.user.id, client };
}

async function main() {
  const a = await makeUser("a");
  const b = await makeUser("b");
  try {
    // Seed one job + source account for user A via the service role (as the worker will).
    const job = await admin.from("jobs").insert({ user_id: a.id, source_job_id: "rls-1", company: "Test Co", job_url: "https://example.com/j" }).select("id").single();
    if (job.error) throw job.error;
    const jobId = job.data.id as string;
    const acct = await admin.from("source_accounts").insert({ user_id: a.id, portal_url: "https://example.com", portal_username: "u", portal_password_enc: "secret" });
    if (acct.error) throw acct.error;

    const profA = await a.client.from("profiles").select("user_id, email").maybeSingle();
    check("new user gets a profile automatically", profA.data?.user_id === a.id, profA.error?.message);

    const upd = await a.client.from("profiles").update({ full_name: "Tester A" }).eq("user_id", a.id).select("full_name").single();
    check("user can edit own profile", upd.data?.full_name === "Tester A", upd.error?.message);

    const otherProf = await b.client.from("profiles").update({ full_name: "Hacked" }).eq("user_id", a.id).select();
    check("user cannot edit another user's profile", (otherProf.data ?? []).length === 0, otherProf.error?.message);

    const seeOwn = await a.client.from("jobs").select("id").eq("id", jobId);
    check("user sees own job", seeOwn.data?.length === 1, seeOwn.error?.message);

    const seeOther = await b.client.from("jobs").select("id").eq("id", jobId);
    check("user cannot see another user's job", (seeOther.data ?? []).length === 0, seeOther.error?.message);

    const yes = await a.client.from("jobs").update({ apply_status: "applied", decided_at: new Date().toISOString() }).eq("id", jobId).select("apply_status").single();
    check("user can mark own job applied", yes.data?.apply_status === "applied", yes.error?.message);

    const noReason = await a.client.from("jobs").update({ apply_status: "not_applied", not_applied_reason: "" }).eq("id", jobId);
    check("'not applied' without a reason is rejected", Boolean(noReason.error));

    const withReason = await a.client.from("jobs").update({ apply_status: "not_applied", not_applied_reason: "Location mismatch" }).eq("id", jobId);
    check("'not applied' with a reason is accepted", !withReason.error, withReason.error?.message);

    const otherCol = await a.client.from("jobs").update({ company: "Changed" }).eq("id", jobId);
    check("user cannot edit worker-owned columns", Boolean(otherCol.error));

    const bDecides = await b.client.from("jobs").update({ apply_status: "applied" }).eq("id", jobId).select();
    check("user cannot decide another user's job", (bDecides.data ?? []).length === 0, bDecides.error?.message);

    const insertJob = await a.client.from("jobs").insert({ user_id: a.id, source_job_id: "x", job_url: "https://example.com" });
    check("user cannot insert jobs directly", Boolean(insertJob.error));

    const pw = await a.client.from("source_accounts").select("portal_password_enc");
    check("user cannot read the encrypted portal password", Boolean(pw.error));

    const acctOwn = await a.client.from("source_accounts").select("portal_username").maybeSingle();
    check("user can see own connection (without password)", acctOwn.data?.portal_username === "u", acctOwn.error?.message);

    const acctOther = await b.client.from("source_accounts").select("portal_username");
    check("user cannot see another user's connection", (acctOther.data ?? []).length === 0, acctOther.error?.message);

    const stats = await a.client.rpc("dashboard_stats", {}).single<{ pushed: number; not_applied: number }>();
    check("dashboard stats count own jobs for today", Number(stats.data?.pushed) === 1 && Number(stats.data?.not_applied) === 1, stats.error?.message ?? JSON.stringify(stats.data));

    const statsB = await b.client.rpc("dashboard_stats", {}).single<{ pushed: number }>();
    check("dashboard stats exclude other users", Number(statsB.data?.pushed) === 0, statsB.error?.message);

    // Profile change tracking (drives PDF rebuilds)
    const before = await admin.from("profiles").select("updated_at").eq("user_id", a.id).single();
    await admin.from("profiles").update({ preview_pdf_path: `${a.id}/preview.pdf`, preview_rendered_at: new Date().toISOString() }).eq("user_id", a.id);
    const afterWorker = await admin.from("profiles").select("updated_at").eq("user_id", a.id).single();
    check("worker bookkeeping does not mark the profile as changed", before.data?.updated_at === afterWorker.data?.updated_at);
    await a.client.from("profiles").update({ phone: "555-0199" }).eq("user_id", a.id);
    const afterUser = await admin.from("profiles").select("updated_at").eq("user_id", a.id).single();
    check("a real profile edit marks the profile as changed", afterUser.data?.updated_at !== afterWorker.data?.updated_at);
    const setPreview = await a.client.from("profiles").update({ preview_pdf_path: "x/evil.pdf" }).eq("user_id", a.id);
    check("user cannot change preview/PDF bookkeeping fields", Boolean(setPreview.error));
    const setPdf = await a.client.from("jobs").update({ resume_pdf_path: "x/evil.pdf" }).eq("id", jobId);
    check("user cannot point a job at another PDF", Boolean(setPdf.error));

    // Stored PDFs: owner can open, others cannot
    const pdfPath = `${a.id}/${jobId}.pdf`;
    const up = await admin.storage.from("resumes").upload(pdfPath, new Blob(["%PDF-1.4\n%%EOF"], { type: "application/pdf" }), { upsert: true });
    check("worker can upload a resume PDF", !up.error, up.error?.message);
    const ownLink = await a.client.storage.from("resumes").createSignedUrl(pdfPath, 60);
    check("user can open own resume PDF", Boolean(ownLink.data?.signedUrl), ownLink.error?.message);
    const otherLink = await b.client.storage.from("resumes").createSignedUrl(pdfPath, 60);
    check("user cannot open another user's resume PDF", !otherLink.data?.signedUrl);
    const anonLink = await createClient(URL, process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!).storage.from("resumes").createSignedUrl(pdfPath, 60);
    check("signed-out visitor cannot open a resume PDF", !anonLink.data?.signedUrl);
    await admin.storage.from("resumes").remove([pdfPath]);

    await admin.from("jobs").update({ processing_status: "failed", processing_error: "x" }).eq("id", jobId);
    const retry = await a.client.rpc("retry_job", { p_job_id: jobId });
    const after = await admin.from("jobs").select("processing_status").eq("id", jobId).single();
    check("retry puts a failed job back in the queue", !retry.error && after.data?.processing_status === "pending", retry.error?.message);
  } finally {
    await admin.auth.admin.deleteUser(a.id);
    await admin.auth.admin.deleteUser(b.id);
  }
  console.log(failures ? `\n${failures} check(s) failed.` : "\nAll checks passed. Temporary users deleted.");
  process.exit(failures ? 1 : 0);
}

main().catch(async (e) => {
  console.error("Error:", e.message ?? e);
  process.exit(1);
});
