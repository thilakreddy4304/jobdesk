import { Suspense } from "react";
import { signOut } from "@/app/login/actions";
import { createClient } from "@/lib/supabase/server";
import { Nav } from "./nav";

async function UserBadge() {
  const supabase = await createClient();
  const { data } = await supabase.from("profiles").select("full_name, email").maybeSingle();
  return (
    <div className="min-w-0">
      <div className="truncate text-sm font-semibold text-slate-900">{data?.full_name || "Your profile"}</div>
      <div className="truncate text-xs text-slate-500">{data?.email}</div>
    </div>
  );
}

export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r border-slate-200 bg-white">
        <div className="px-6 py-6 text-xl font-semibold text-blue-800">JobDesk</div>
        <div className="flex-1 px-3">
          <Nav />
        </div>
        <div className="space-y-2 border-t border-slate-200 p-4">
          <Suspense fallback={<div className="h-9" />}>
            <UserBadge />
          </Suspense>
          <form action={signOut}>
            <button type="submit" className="text-sm font-medium text-red-600 hover:underline">Sign out</button>
          </form>
        </div>
      </aside>
      <main className="min-w-0 flex-1 p-8">{children}</main>
    </div>
  );
}
