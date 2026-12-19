import type { NextRequest } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { RESUME_BUCKET } from "@/lib/types";

const slug = (s: string) => s.replace(/[^A-Za-z0-9]+/g, "_").replace(/^_|_$/g, "");

/** Redirects to a short-lived link for the job's compiled PDF. `?download=1` saves it instead of opening it. */
export async function GET(request: NextRequest, ctx: RouteContext<"/api/jobs/[id]/resume">) {
  const { id } = await ctx.params;
  const supabase = await createClient();

  // RLS limits both queries, and the storage link, to the signed-in user's own data.
  const [{ data: job }, { data: profile }] = await Promise.all([
    supabase.from("jobs").select("company, resume_pdf_path, files_removed_at").eq("id", id).maybeSingle(),
    supabase.from("profiles").select("full_name").maybeSingle(),
  ]);
  if (!job) return new Response("Not found", { status: 404 });
  if (!job.resume_pdf_path && job.files_removed_at) {
    return new Response("This resume was removed to save storage (7 days after Not applied, 90 days after Applied).", { status: 410 });
  }
  if (!job.resume_pdf_path) {
    return new Response("This resume is still being prepared. Try again in a few minutes.", { status: 409 });
  }

  const download = request.nextUrl.searchParams.get("download") === "1";
  const filename = `${slug(profile?.full_name ?? "") || "Resume"}_${slug(job.company) || "Job"}.pdf`;
  const { data, error } = await supabase.storage
    .from(RESUME_BUCKET)
    .createSignedUrl(job.resume_pdf_path, 120, download ? { download: filename } : undefined);
  if (error || !data) return new Response("Could not open the resume. Please try again.", { status: 502 });
  return Response.redirect(data.signedUrl, 302);
}
