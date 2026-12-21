# JobDesk

JobDesk is a small job-application tracker that works alongside a job-feed portal. Each morning the portal publishes jobs with a ready-made resume for each one. JobDesk:

1. **copies the new jobs** from the user's portal account. It only reads; it never clicks anything there.
2. **rewrites each resume** with an AI model: same facts, numbers and tools, new wording.
3. **fills in the user's own details** (name, contact details, employers, education) from their JobDesk profile and builds a PDF.
4. **tracks applications:** each job has a job link, location, resume (view/download) and **Applied: Yes / No**. "No" asks for a reason.

It supports several users, each with their own login, profile and portal account. Everything runs on free tiers except the AI calls, which cost about 0.08¢ per resume (`gpt-6-luna`).

```
portal ────(Playwright, read-only)──► worker (Python, GitHub Actions) ──► Supabase (Postgres, Auth, Storage)
                                        │  extract text → OpenAI rewrite → LaTeX PDF           ▲
                                        └───────────────────────────────────────────────────────┤
                                                                     web app (Next.js, Vercel) ─┘
```

## Repository layout

| Path | What it is |
|---|---|
| `web/` | Next.js 16 app: login, dashboard, profile, settings, resume links |
| `worker/` | Python worker: `portal/` reads the job portal, `pipeline/` runs scrape → rewrite → PDF → retention, `render/` fills the LaTeX template |
| `templates/resume/` | LaTeX resume templates (`resume.tex.j2` is active, `overleaf.tex.j2` is the alternative) |
| `supabase/migrations/` | Database schema, access rules and storage buckets. Run them in order. |
| `.github/workflows/worker.yml` | Runs the worker (scheduled, manual, or triggered by the web app) |
| `tests/e2e.py` | Browser end-to-end test (36 checks) |
| `docs/DECISIONS.md` | Every product and engineering decision, with reasons, trade-offs and outcomes |

## Running it locally

**You need:**
- Node.js 20.9 or newer
- Python 3.13
- [Tectonic](https://tectonic-typesetting.github.io/), the LaTeX engine (`brew install tectonic` on macOS)
- a Supabase project
- an OpenAI API key

**1. Database.** In the Supabase SQL Editor, run `supabase/migrations/0001_init.sql` through `0006_deleted_users.sql` in order.

**2. Settings.** Copy the examples and fill them in. Both `.env` files are git-ignored.
```bash
cp web/.env.example web/.env          # Supabase URL + keys, CRED_ENCRYPTION_KEY (openssl rand -base64 32)
cp worker/.env.example worker/.env    # same Supabase project and CRED_ENCRYPTION_KEY, plus OPENAI_API_KEY
```
`CRED_ENCRYPTION_KEY` must be the same in both files and must never change once users have saved their portal passwords. `SOURCE_PORTAL_NAME` (optional) sets the portal name shown in the app.

**3. Web app.**
```bash
cd web && npm install && npm run dev   # http://localhost:3000
```
Sign up, fill in your **Profile**, and connect your portal account in **Settings**.

**4. Worker.**
```bash
cd worker
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium

.venv/bin/python -m pipeline.run --dry-run   # log in and show what would be imported; writes nothing
.venv/bin/python -m pipeline.run             # import new jobs, rewrite resumes, build PDFs
```
Other useful commands (run in `worker/`):

| Command | What it does |
|---|---|
| `python -m pipeline.rewrite path/to/resume.pdf` | Rewrite one resume and print the result |
| `python -m pipeline.render_jobs --force` | Rebuild pending PDFs after changing the template |
| `python -m pipeline.retention --dry-run` | Show which files the retention rules would remove |
| `python -m render out.pdf` | Build a PDF from fictional sample content |

## Tests

```bash
worker/.venv/bin/python tests/e2e.py                          # needs the web app running
cd web && npx tsx --tsconfig tsconfig.json scripts/rls-check.ts  # database access rules (25 checks)
```
Both create temporary users in the Supabase project from `web/.env` and delete them afterwards.

## Deploying

- **Worker:** GitHub Actions (`.github/workflows/worker.yml`). It needs the repository secrets `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `CRED_ENCRYPTION_KEY` and `OPENAI_API_KEY`.
  - On weekday mornings it is started on time by an external scheduler (cron-job.org) through GitHub's API. GitHub's own schedule runs hourly as a backup.
  - The exact schedule and request are in the comments at the top of the workflow file.
- **Web app:** Vercel, with the project root set to `web/`. Set the same variables as `web/.env`, plus `GITHUB_DISPATCH_TOKEN` and `GITHUB_REPO`, so that saving a profile rebuilds resumes right away.

## How the important parts behave

Summaries; details and reasons are in `docs/DECISIONS.md`.

- **What gets imported:**
  - every job on the portal's Latest tab
  - today's jobs from its Applied and Not Applied tabs, which catches jobs someone already marked on the portal
  - only once the portal's resume status is `completed`
  - not if its resume ID or job URL is already in JobDesk
- **Decisions stay separate.** Every imported job starts as "To review". Yes/No is never copied to or from the portal.
- **Privacy:**
  - Portal passwords are stored encrypted.
  - Only a resume's summary, experience and projects are sent to OpenAI, never the name, contact details or education, and OpenAI is told not to store them.
  - Users can only read their own rows and files (row-level security).
- **Storage:**
  - Original portal PDFs are kept only while a rewrite is failing.
  - Built PDFs are removed 7 days after "Not applied" and 90 days after "Applied". The job record stays.
  - Deleting a user in Supabase deletes all their database rows right away. Their PDFs are deleted 30 days later, so a mistaken deletion can still be recovered from Storage.
