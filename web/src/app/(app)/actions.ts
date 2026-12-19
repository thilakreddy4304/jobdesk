"use server";

import { refresh } from "next/cache";
import { requireUserId } from "@/lib/auth";
import { createClient } from "@/lib/supabase/server";

export type ActionResult = { error?: string };

// Each action re-checks the session; RLS and column grants also restrict users to their own rows
// and to the decision columns only.

export async function markApplied(jobId: string): Promise<ActionResult> {
  await requireUserId();
  const supabase = await createClient();
  const { error } = await supabase
    .from("jobs")
    .update({ apply_status: "applied", not_applied_reason: null, decided_at: new Date().toISOString() })
    .eq("id", jobId);
  if (error) return { error: error.message };
  refresh();
  return {};
}

export async function markNotApplied(jobId: string, reason: string): Promise<ActionResult> {
  await requireUserId();
  const clean = reason.trim().slice(0, 500);
  if (!clean) return { error: "Please give a reason." };
  const supabase = await createClient();
  const { error } = await supabase
    .from("jobs")
    .update({ apply_status: "not_applied", not_applied_reason: clean, decided_at: new Date().toISOString() })
    .eq("id", jobId);
  if (error) return { error: error.message };
  refresh();
  return {};
}

export async function resetDecision(jobId: string): Promise<ActionResult> {
  await requireUserId();
  const supabase = await createClient();
  const { error } = await supabase
    .from("jobs")
    .update({ apply_status: "pending", not_applied_reason: null, decided_at: null })
    .eq("id", jobId);
  if (error) return { error: error.message };
  refresh();
  return {};
}

export async function retryJob(jobId: string): Promise<ActionResult> {
  await requireUserId();
  const supabase = await createClient();
  const { error } = await supabase.rpc("retry_job", { p_job_id: jobId });
  if (error) return { error: error.message };
  refresh();
  return {};
}
