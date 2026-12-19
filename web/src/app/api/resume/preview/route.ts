import { createClient } from "@/lib/supabase/server";
import { RESUME_BUCKET } from "@/lib/types";

/** Opens the latest compiled profile preview (built by the worker after each profile change). */
export async function GET() {
  const supabase = await createClient();
  const { data: profile } = await supabase.from("profiles").select("preview_pdf_path").maybeSingle();
  if (!profile?.preview_pdf_path) {
    return new Response(
      "Your preview is being prepared. It appears a few minutes after you save your profile.",
      { status: 409, headers: { "Content-Type": "text/plain; charset=utf-8" } },
    );
  }
  const { data, error } = await supabase.storage.from(RESUME_BUCKET).createSignedUrl(profile.preview_pdf_path, 120);
  if (error || !data) return new Response("Could not open the preview. Please try again.", { status: 502 });
  return Response.redirect(data.signedUrl, 302);
}
