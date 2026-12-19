import "server-only";
import { redirect } from "next/navigation";
import { getUserId } from "@/lib/supabase/server";

/** Verified user id for Server Components / Actions; sends signed-out visitors to /login. */
export async function requireUserId(): Promise<string> {
  const id = await getUserId();
  if (!id) redirect("/login");
  return id;
}
