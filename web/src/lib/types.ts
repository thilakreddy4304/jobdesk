/**
 * Rewritten resume content produced by the worker (worker/pipeline/schema.py mirrors this).
 * Text may contain **bold** markers, which the LaTeX template prints in bold.
 */
export type ResumeContent = {
  summary: string;
  experience: { title: string; bullets: string[] }[]; // most recent role first
  projects: { name: string; tech: string; bullets: string[] }[];
  skills: { category: string; items: string }[];
  certifications: string[];
};

export type WorkHistoryEntry = {
  company: string;
  title_override: string; // empty = use the title from each tailored resume
  location: string;
  dates: string; // free text, e.g. "May 2025 - Present"
};

export type EducationEntry = {
  school: string;
  degree: string;
  location: string;
  dates: string;
};

export type Profile = {
  user_id: string;
  full_name: string;
  email: string;
  phone: string;
  location: string;
  linkedin_url: string;
  timezone: string;
  work_history: WorkHistoryEntry[];
  education: EducationEntry[];
  updated_at: string; // last change to resume-relevant details
  preview_pdf_path: string | null;
  preview_rendered_at: string | null;
};

export type ProcessingStatus = "pending" | "processing" | "ready" | "failed";
export type ApplyStatus = "pending" | "applied" | "not_applied";

export type Job = {
  id: string;
  source_job_id: string;
  company: string;
  job_title: string | null;
  category: string | null;
  job_url: string;
  work_location: string;
  pushed_at: string;
  processing_status: ProcessingStatus;
  processing_error: string | null;
  apply_status: ApplyStatus;
  not_applied_reason: string | null;
  decided_at: string | null;
  resume_pdf_path: string | null;
  rendered_at: string | null;
  render_error: string | null;
  files_removed_at: string | null; // PDF + rewritten text removed by the retention cleanup
};

export const JOB_LIST_COLUMNS =
  "id, source_job_id, company, job_title, category, job_url, work_location, pushed_at, processing_status, processing_error, apply_status, not_applied_reason, decided_at, resume_pdf_path, rendered_at, render_error, files_removed_at";

export const RESUME_BUCKET = "resumes";

export const NOT_APPLIED_REASONS = [
  "Location mismatch",
  "Not qualified / skills mismatch",
  "Job expired or closed",
  "Visa / sponsorship",
  "Already applied",
  "Salary / level mismatch",
  "Other",
] as const;
