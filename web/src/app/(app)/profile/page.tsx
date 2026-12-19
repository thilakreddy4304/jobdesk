import { Suspense } from "react";
import { createClient } from "@/lib/supabase/server";
import type { Profile } from "@/lib/types";
import { ProfileForm } from "./profile-form";

export default function ProfilePage() {
  return (
    <div className="max-w-4xl space-y-6">
      <div className="card p-6">
        <h1 className="text-2xl font-semibold">Profile</h1>
        <p className="mt-1 text-sm text-slate-500">
          These details are stamped onto every resume. After you save, resumes for jobs still waiting for review are
          rebuilt within a few minutes. Jobs you already marked keep the resume you used.
        </p>
      </div>
      <Suspense fallback={<div className="card h-96 animate-pulse" />}>
        <ProfileLoader />
      </Suspense>
    </div>
  );
}

async function ProfileLoader() {
  const supabase = await createClient();
  const { data, error } = await supabase.from("profiles").select("*").maybeSingle();
  if (error || !data) {
    return <div className="card p-6 text-sm text-red-600">Could not load your profile{error ? `: ${error.message}` : "."}</div>;
  }
  return <ProfileForm profile={data as Profile} timezones={Intl.supportedValuesOf("timeZone")} />;
}
