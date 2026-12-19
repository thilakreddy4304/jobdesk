"use client";

import { useActionState, useState } from "react";
import type { EducationEntry, Profile, WorkHistoryEntry } from "@/lib/types";
import { saveProfile, type SaveState } from "./actions";

const emptyWork: WorkHistoryEntry = { company: "", title_override: "", location: "", dates: "" };
const emptyEdu: EducationEntry = { school: "", degree: "", location: "", dates: "" };

function Field(props: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium text-slate-700">{props.label}</span>
      {props.children}
      {props.hint ? <span className="mt-1 block text-xs text-slate-500">{props.hint}</span> : null}
    </label>
  );
}

/** Editable list of rows with add / move up / move down / remove. */
function ListEditor<T extends Record<string, string>>(props: {
  items: T[];
  setItems: (items: T[]) => void;
  empty: T;
  fields: { key: keyof T & string; label: string; placeholder: string }[];
  addLabel: string;
  rowTitle: (i: number) => string;
  max: number;
}) {
  const { items, setItems } = props;
  const update = (i: number, key: keyof T, value: string) =>
    setItems(items.map((it, j) => (j === i ? { ...it, [key]: value } : it)));
  const move = (i: number, d: -1 | 1) => {
    const next = [...items];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    setItems(next);
  };
  return (
    <div className="space-y-4">
      {items.map((item, i) => (
        <div key={i} className="rounded-xl border border-slate-200 p-4">
          <div className="mb-3 flex items-center justify-between">
            <span className="text-sm font-semibold text-slate-700">{props.rowTitle(i)}</span>
            <div className="flex gap-3 text-xs font-medium">
              <button type="button" disabled={i === 0} onClick={() => move(i, -1)} className="text-slate-500 hover:text-slate-900 disabled:opacity-30">↑ Up</button>
              <button type="button" disabled={i === items.length - 1} onClick={() => move(i, 1)} className="text-slate-500 hover:text-slate-900 disabled:opacity-30">↓ Down</button>
              <button type="button" onClick={() => setItems(items.filter((_, j) => j !== i))} className="text-red-600 hover:underline">Remove</button>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {props.fields.map((f) => (
              <Field key={f.key} label={f.label}>
                <input value={item[f.key]} onChange={(e) => update(i, f.key, e.target.value)} placeholder={f.placeholder} className="input" />
              </Field>
            ))}
          </div>
        </div>
      ))}
      {items.length < props.max ? (
        <button type="button" className="btn-secondary" onClick={() => setItems([...items, { ...props.empty }])}>
          + {props.addLabel}
        </button>
      ) : null}
    </div>
  );
}

export function ProfileForm({ profile, timezones }: { profile: Profile; timezones: string[] }) {
  const [state, action, pending] = useActionState<SaveState, FormData>(saveProfile, {});
  const [work, setWork] = useState<WorkHistoryEntry[]>(profile.work_history.length ? profile.work_history : [{ ...emptyWork }]);
  const [edu, setEdu] = useState<EducationEntry[]>(profile.education.length ? profile.education : [{ ...emptyEdu }]);

  return (
    <form action={action} className="space-y-6">
      <input type="hidden" name="work_history" value={JSON.stringify(work)} />
      <input type="hidden" name="education" value={JSON.stringify(edu)} />

      <section className="card space-y-4 p-6">
        <h2 className="text-lg font-semibold">Contact details</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Full name"><input name="full_name" defaultValue={profile.full_name} required className="input" /></Field>
          <Field label="Phone"><input name="phone" defaultValue={profile.phone} className="input" /></Field>
          <Field label="Email (shown on resumes)"><input name="email" type="email" defaultValue={profile.email} className="input" /></Field>
          <Field label="Location" hint="e.g. Dallas, TX"><input name="location" defaultValue={profile.location} className="input" /></Field>
          <Field label="LinkedIn URL" hint="Optional. Left off the resume when blank.">
            <input name="linkedin_url" type="url" defaultValue={profile.linkedin_url} placeholder="https://www.linkedin.com/in/…" className="input" />
          </Field>
          <Field label="Your timezone" hint="Used for “today” on the dashboard.">
            <select name="timezone" defaultValue={profile.timezone} className="input">
              {timezones.map((tz) => <option key={tz} value={tz}>{tz}</option>)}
            </select>
          </Field>
        </div>
      </section>

      <section className="card space-y-4 p-6">
        <div>
          <h2 className="text-lg font-semibold">Work history</h2>
          <p className="text-sm text-slate-500">
            Most recent first. Each tailored resume&apos;s roles are placed under these employers in order. Leave
            &ldquo;Title&rdquo; blank to keep the job title from each tailored resume.
          </p>
        </div>
        <ListEditor
          items={work} setItems={setWork} empty={emptyWork} max={8} addLabel="Add employer"
          rowTitle={(i) => (i === 0 ? "Most recent employer" : `Employer ${i + 1}`)}
          fields={[
            { key: "company", label: "Company", placeholder: "Company name" },
            { key: "dates", label: "Dates", placeholder: "May 2025 - Present" },
            { key: "location", label: "Location (optional)", placeholder: "Dallas, TX" },
            { key: "title_override", label: "Title (optional)", placeholder: "Use title from each resume" },
          ]}
        />
      </section>

      <section className="card space-y-4 p-6">
        <h2 className="text-lg font-semibold">Education</h2>
        <ListEditor
          items={edu} setItems={setEdu} empty={emptyEdu} max={5} addLabel="Add education"
          rowTitle={(i) => `Education ${i + 1}`}
          fields={[
            { key: "school", label: "University", placeholder: "University name" },
            { key: "degree", label: "Degree / course", placeholder: "M.S. Business Analytics" },
            { key: "dates", label: "Dates", placeholder: "Aug 2020 - May 2022" },
            { key: "location", label: "Location (optional)", placeholder: "Denton, TX" },
          ]}
        />
      </section>

      <div className="flex items-center gap-3">
        <button type="submit" disabled={pending} className="btn-primary">{pending ? "Saving…" : "Save profile"}</button>
        <a href="/api/resume/preview" target="_blank" rel="noopener noreferrer" className="btn-secondary">Preview resume</a>
        {state.error ? <span className="text-sm text-red-600">{state.error}</span> : null}
        {state.savedAt && !state.error ? (
          <span className="text-sm text-green-700">Saved. Resumes waiting for review will update within a few minutes.</span>
        ) : null}
      </div>
    </form>
  );
}
