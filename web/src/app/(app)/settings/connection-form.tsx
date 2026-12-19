"use client";

import { useActionState } from "react";
import { removeSourceAccount, saveSourceAccount, type ConnState } from "./actions";

type Account = { portal_url: string; portal_username: string; is_active: boolean } | null;

export function ConnectionForm({ account }: { account: Account }) {
  const [state, action, pending] = useActionState<ConnState, FormData>(saveSourceAccount, {});
  return (
    <div className="space-y-4">
      <form action={action} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block sm:col-span-2">
            <span className="mb-1 block text-sm font-medium text-slate-700">Portal link</span>
            <input name="portal_url" type="url" required defaultValue={account?.portal_url ?? ""} placeholder="https://portal.example.com/dashboard" className="input" />
          </label>
          <label className="block">
            <span className="mb-1 block text-sm font-medium text-slate-700">Username</span>
            <input name="portal_username" required autoComplete="off" defaultValue={account?.portal_username ?? ""} className="input" />
          </label>
          <label className="block">
            <span className="mb-1 block text-sm font-medium text-slate-700">Password</span>
            <input
              name="portal_password" type="password" autoComplete="new-password" required={!account}
              placeholder={account ? "Saved. Leave blank to keep it" : ""} className="input"
            />
          </label>
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" name="is_active" defaultChecked={account?.is_active ?? true} className="size-4" />
          Fetch new jobs automatically
        </label>
        <div className="flex items-center gap-3">
          <button type="submit" disabled={pending} className="btn-primary">{pending ? "Saving…" : account ? "Update connection" : "Connect"}</button>
          {state.error ? <span className="text-sm text-red-600">{state.error}</span> : null}
          {state.savedAt && !state.error ? <span className="text-sm text-green-700">Saved.</span> : null}
        </div>
      </form>
      {account ? (
        <form action={removeSourceAccount}>
          <button type="submit" className="text-sm font-medium text-red-600 hover:underline">Disconnect and delete saved login</button>
        </form>
      ) : null}
    </div>
  );
}
