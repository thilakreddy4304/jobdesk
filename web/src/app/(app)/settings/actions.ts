"use server";

import { refresh } from "next/cache";
import { requireUserId } from "@/lib/auth";
import { encryptSecret } from "@/lib/crypto";
import { createAdminClient } from "@/lib/supabase/admin";

export type ConnState = { error?: string; savedAt?: number };

/** Saves the source-portal login. The password is encrypted here and never sent back to the browser. */
export async function saveSourceAccount(_prev: ConnState, formData: FormData): Promise<ConnState> {
  const userId = await requireUserId();
  const portal_url = String(formData.get("portal_url") ?? "").trim();
  const portal_username = String(formData.get("portal_username") ?? "").trim();
  const password = String(formData.get("portal_password") ?? "");
  const is_active = formData.get("is_active") === "on";

  let url: URL;
  try {
    url = new URL(portal_url);
  } catch {
    return { error: "Enter the full portal link, starting with https://" };
  }
  if (url.protocol !== "https:") return { error: "The portal link must start with https://" };
  if (!portal_username) return { error: "Enter the portal username." };

  const admin = createAdminClient();
  const { data: existing } = await admin.from("source_accounts").select("user_id").eq("user_id", userId).maybeSingle();
  if (!existing && !password) return { error: "Enter the portal password." };

  const row: Record<string, unknown> = { user_id: userId, portal_url: url.toString(), portal_username, is_active };
  if (password) {
    try {
      row.portal_password_enc = encryptSecret(password);
    } catch (e) {
      return { error: `Server is missing its encryption key: ${(e as Error).message}` };
    }
  }

  const { error } = existing
    ? await admin.from("source_accounts").update(row).eq("user_id", userId)
    : await admin.from("source_accounts").insert(row);
  if (error) return { error: error.message };
  refresh();
  return { savedAt: Date.now() };
}

export async function removeSourceAccount(): Promise<void> {
  const userId = await requireUserId();
  await createAdminClient().from("source_accounts").delete().eq("user_id", userId);
  refresh();
}
