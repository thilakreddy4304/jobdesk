"use server";

import { refresh } from "next/cache";
import { requireUserId } from "@/lib/auth";
import { createClient } from "@/lib/supabase/server";
import { requestRender } from "@/lib/trigger-render";
import type { EducationEntry, WorkHistoryEntry } from "@/lib/types";

export type SaveState = { error?: string; savedAt?: number };

const str = (v: unknown, max = 200) => (typeof v === "string" ? v.trim().slice(0, max) : "");

function parseList<T>(raw: FormDataEntryValue | null, pick: (o: Record<string, unknown>) => T, max: number): T[] {
  try {
    const arr = JSON.parse(String(raw ?? "[]"));
    return Array.isArray(arr) ? arr.slice(0, max).map((o) => pick(o ?? {})) : [];
  } catch {
    return [];
  }
}

export async function saveProfile(_prev: SaveState, formData: FormData): Promise<SaveState> {
  const userId = await requireUserId();

  const timezone = str(formData.get("timezone"), 64);
  if (timezone && !Intl.supportedValuesOf("timeZone").includes(timezone)) return { error: "Unknown timezone." };

  const linkedin = str(formData.get("linkedin_url"), 300);
  if (linkedin && !/^https?:\/\//i.test(linkedin)) return { error: "LinkedIn URL must start with https://" };

  const work_history = parseList<WorkHistoryEntry>(formData.get("work_history"), (o) => ({
    company: str(o.company), title_override: str(o.title_override), location: str(o.location), dates: str(o.dates, 60),
  }), 8).filter((w) => w.company || w.title_override || w.dates);

  const education = parseList<EducationEntry>(formData.get("education"), (o) => ({
    school: str(o.school), degree: str(o.degree), location: str(o.location), dates: str(o.dates, 60),
  }), 5).filter((e) => e.school || e.degree);

  const supabase = await createClient();
  const { error } = await supabase
    .from("profiles")
    .update({
      full_name: str(formData.get("full_name"), 120),
      email: str(formData.get("email"), 200),
      phone: str(formData.get("phone"), 40),
      location: str(formData.get("location"), 120),
      linkedin_url: linkedin,
      timezone: timezone || "America/New_York",
      work_history,
      education,
    })
    .eq("user_id", userId);
  if (error) return { error: error.message };
  await requestRender();
  refresh();
  return { savedAt: Date.now() };
}
