"use client";

import { useRef, useState, useTransition } from "react";
import { NOT_APPLIED_REASONS, type ApplyStatus } from "@/lib/types";
import { markApplied, markNotApplied, resetDecision, retryJob, type ActionResult } from "./actions";

function useAction() {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string>();
  const run = (fn: () => Promise<ActionResult>, onOk?: () => void) =>
    start(async () => {
      const res = await fn();
      setError(res.error);
      if (!res.error) onOk?.();
    });
  return { pending, error, run };
}

export function DecisionButtons({ jobId, company }: { jobId: string; company: string }) {
  const { pending, error, run } = useAction();
  const dialog = useRef<HTMLDialogElement>(null);
  const [reason, setReason] = useState<string>("");
  const [details, setDetails] = useState("");

  const fullReason = reason === "Other" ? details.trim() : [reason, details.trim()].filter(Boolean).join(" — ");
  const canSubmit = Boolean(reason) && (reason !== "Other" || details.trim().length > 0);

  return (
    <div>
      <div className="flex gap-1.5">
        <button
          type="button" disabled={pending} onClick={() => dialog.current?.showModal()}
          className="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-500 hover:border-red-300 hover:text-red-600 disabled:opacity-50"
        >
          No
        </button>
        <button
          type="button" disabled={pending} onClick={() => run(() => markApplied(jobId))}
          className="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-500 hover:border-green-400 hover:text-green-700 disabled:opacity-50"
        >
          Yes
        </button>
      </div>
      {error ? <p className="mt-1 text-xs text-red-600">{error}</p> : null}

      <dialog ref={dialog} className="m-auto w-full max-w-md rounded-2xl p-0 shadow-xl">
        <form
          method="dialog"
          className="space-y-4 p-6"
          onSubmit={(e) => {
            e.preventDefault();
            if (!canSubmit) return;
            run(() => markNotApplied(jobId, fullReason), () => {
              dialog.current?.close();
              setReason("");
              setDetails("");
            });
          }}
        >
          <div>
            <h2 className="text-lg font-semibold">Why didn&apos;t you apply?</h2>
            <p className="text-sm text-slate-500">{company}</p>
          </div>
          <select required value={reason} onChange={(e) => setReason(e.target.value)} className="input">
            <option value="" disabled>Choose a reason…</option>
            {NOT_APPLIED_REASONS.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
          <textarea
            value={details} onChange={(e) => setDetails(e.target.value)} rows={3} maxLength={400}
            placeholder={reason === "Other" ? "Describe the reason (required)" : "Details (optional)"}
            required={reason === "Other"} className="input"
          />
          {error ? <p className="text-sm text-red-600">{error}</p> : null}
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => dialog.current?.close()}>Cancel</button>
            <button type="submit" disabled={!canSubmit || pending} className="btn-primary">
              {pending ? "Saving…" : "Mark as not applied"}
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}

export function DecisionSummary({ jobId, status, reason }: { jobId: string; status: ApplyStatus; reason: string | null }) {
  const { pending, error, run } = useAction();
  return (
    <div className="text-xs">
      <div className="flex items-center gap-2">
        <span className={status === "applied" ? "font-semibold text-green-700" : "font-semibold text-red-600"}>
          {status === "applied" ? "Yes" : "No"}
        </span>
        <button
          type="button" disabled={pending} onClick={() => run(() => resetDecision(jobId))}
          className="text-slate-500 hover:text-slate-800 hover:underline disabled:opacity-50"
        >
          Undo
        </button>
      </div>
      {reason ? <p className="mt-0.5 max-w-56 text-slate-500" title={reason}>{reason}</p> : null}
      {error ? <p className="mt-1 text-red-600">{error}</p> : null}
    </div>
  );
}

export function RetryButton({ jobId, label = "Retry" }: { jobId: string; label?: string }) {
  const { pending, error, run } = useAction();
  return (
    <span>
      <button
        type="button" disabled={pending} onClick={() => run(() => retryJob(jobId))}
        className="font-medium text-blue-700 hover:underline disabled:opacity-50"
      >
        {pending ? "Queued…" : label}
      </button>
      {error ? <span className="ml-1 text-red-600">{error}</span> : null}
    </span>
  );
}
