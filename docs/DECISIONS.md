# JobDesk: decision log

This file records every product and engineering decision made while building JobDesk: what was decided, why, what it costs, and how it turned out. It is meant for the owner and for anyone maintaining the project later. Add a new entry when a decision changes rather than rewriting history.

Each entry uses the same four parts:
- **Decision:** what was decided.
- **Why:** the reason for it.
- **Trade-off:** what it costs or gives up.
- **Outcome:** what happened when it was built and tested.

Dates are when the decision was made. "Owner" means the decision came from the project owner. "Engineering" means it was an implementation choice made to meet the owner's requirements.

**What JobDesk is.** It works alongside a job-feed portal, called "the portal" in this document. Its name and address are deliberately kept out of this public repository (decision 3.6). Every morning the portal pushes jobs, each with a tailored resume. JobDesk does five things:
1. copies those jobs automatically
2. rewrites each resume's wording
3. fills each resume with the user's own profile (name, contact details, employers, education)
4. builds a PDF from it
5. lets the user track Applied / Not applied

Portal-specific notes (pages, fields, quirks) are kept outside this repository.

---

## Contents
1. [Product scope](#1-product-scope)
2. [Architecture and hosting](#2-architecture-and-hosting)
3. [Security and privacy](#3-security-and-privacy)
4. [Reading the portal](#4-reading-the-portal)
5. [Which jobs get imported](#5-which-jobs-get-imported)
6. [Schedule and speed](#6-schedule-and-speed)
7. [AI rewriting](#7-ai-rewriting)
8. [Resume PDFs](#8-resume-pdfs)
9. [Dashboard and profile](#9-dashboard-and-profile)
10. [Storage and retention](#10-storage-and-retention)
11. [Failure handling and monitoring](#11-failure-handling-and-monitoring)
12. [Open items](#12-open-items)

---

## 1. Product scope

### 1.1 Build a separate app rather than change the portal (Owner, 2026-12-18)
- **Decision:** JobDesk is its own app with its own login and database. The portal is only a data source.
- **Why:** the owner only has a client login to the portal, with no access to its code or database.
- **Trade-off:**
  - Everything about the portal has to be learned from its web pages, which can change without notice.
  - Data is copied, not shared.
- **Outcome:** a read-only discovery script mapped the site. Findings are in local notes kept outside the repository (decision 3.6). The script and its raw output were deleted on 2026-12-19 (see 3.3).

### 1.2 Several users, each with their own portal account (Owner, 2026-12-18)
- **Decision:** multiple people can sign up. Each user connects their own portal login and sees only their own jobs, profile and resumes. Planned for **up to 10 users** at 50–300 jobs per day each.
- **Why:** the owner wants to offer it to other people, not only use it personally.
- **Trade-off:**
  - Every table needs per-user access rules.
  - Scraping, AI cost and storage grow with the number of users.
- **Outcome:** row-level security and per-column permissions are in place. A 25-point isolation test passes: users can't read or change each other's jobs, profiles, portal passwords or PDFs.

### 1.3 Decisions are never synced between the portal and JobDesk (Owner, 2026-12-18, confirmed 2026-12-19)
- **Decision:**
  - JobDesk never clicks Yes/No on the portal.
  - Yes/No decisions made on the portal are not copied into JobDesk.
  - Every imported job starts as "To review".
- **Why:** the only goal is to bring jobs across. Decisions belong to each JobDesk user.
- **Trade-off:**
  - Users who also click Yes/No on the portal keep two separate records.
  - The portal's Latest tab keeps growing unless users clear it there.
- **Outcome:** the scraper is strictly read-only. Because users still clear the portal's Latest tab, the scraper also reads the other tabs (see 5.2).

### 1.4 PDF only, no Word files (Owner, 2026-12-18)
- **Decision:** resumes are delivered as PDF only. The planned Word (.docx) download was dropped.
- **Why:** one format keeps the layout identical everywhere and halves the rendering work.
- **Trade-off:** users who want to edit a resume by hand must do so outside JobDesk.
- **Outcome:** the Word builder and its packages were removed. The test suite confirms no Word link appears.

---

## 2. Architecture and hosting

### 2.1 Stack: Next.js web app + Python worker + Supabase (Engineering, 2026-12-18)
- **Decision:**
  - **Web:** Next.js 16 (App Router), TypeScript and Tailwind.
  - **Worker:** Python, which handles scraping, AI and PDFs.
  - **Supabase:** Postgres, login, file storage and access rules.
- **Why:**
  - Next.js gives pages and server code in one project, with free hosting on Vercel.
  - Python has the best tools for browser automation (Playwright), PDF text extraction (PyMuPDF) and LaTeX.
  - Supabase covers database, auth and storage on one free plan.
- **Trade-off:** two languages to maintain, and Next.js 16 differs from older versions (`proxy.ts` instead of middleware, async request APIs).
- **Outcome:** all three parts work together locally.
  - End-to-end test (`tests/e2e.py`): 36 of 36 checks pass.
  - Database access rules (`web/scripts/rls-check.ts`): 25 of 25 pass.

### 2.2 Free hosting: Vercel, Supabase Free, GitHub Actions (Owner and Engineering, 2026-12-18)
- **Decision:**
  - **Web app:** Vercel Hobby.
  - **Database, files and login:** Supabase Free.
  - **Worker:** GitHub Actions, in a **public** repository (Owner, 2026-12-19).
- **Why:**
  - Everything is free except the AI calls.
  - Public repositories get unlimited GitHub Actions minutes. A private one gets 2,000 minutes a month, and the 5-minute schedule needs about 2,500–3,000.
- **Trade-off:**
  - The code is publicly visible. No passwords, keys or resumes are in it: those live in GitHub Secrets and Supabase.
  - Vercel Hobby is for non-commercial use, so a paid product would need Vercel Pro.
  - Supabase Free has limits (see 10.1).
- **Outcome:** the workflow file `.github/workflows/worker.yml` is written. The repository and deployment are still to be created (see 12).

### 2.3 Supabase gets explicit permissions (Engineering, 2026-12-18)
- **Decision:** every table permission is granted explicitly (migration `0002_grants.sql`). Signed-in users can read only specific columns, and can change only their decision fields and profile fields.
- **Why:** this Supabase project doesn't grant table permissions automatically. Without the grants, even the worker got "permission denied".
- **Trade-off:** each new column a user must see needs its own grant line (e.g. in `0004`).
- **Outcome:** the isolation tests pass, and users can never read the encrypted portal password column.

---

## 3. Security and privacy

### 3.1 Portal passwords are stored encrypted (Engineering, 2026-12-18)
- **Decision:** the portal password a user enters in Settings is encrypted with AES-256-GCM before it's saved. The worker decrypts it with the same key (`CRED_ENCRYPTION_KEY`).
- **Why:** the worker must log in as each user, so the password can't be one-way hashed. Encryption keeps it unreadable in the database and in backups.
- **Trade-off:** **the key must never change.** Changing it makes every saved password unreadable, and users would have to re-enter them.
- **Outcome:** the test suite confirms the stored value doesn't contain the password. The live scraper logs in with the decrypted password.

### 3.2 Secrets only in `.env` files and GitHub Secrets (Engineering, 2026-12-18)
- **Decision:** credentials and API keys go only in git-ignored `.env` files (`web/`, `worker/`) or GitHub Secrets. They never go in chat or code.
- **Why:** the repository will be public.
- **Trade-off:** each new environment (Vercel, GitHub) needs the values entered by hand.
- **Outcome:** `.gitignore` excludes `.env*` (except examples), the local `discovery/` folder and Claude Code's local settings.
  - `discovery/.env`, which held the portal password in plain text for the exploration script, was deleted on 2026-12-19. The worker uses the encrypted copy saved in Settings.

### 3.3 Discovery data stays local (Engineering, 2026-12-18)
- **Decision:** discovery output stays in the git-ignored local `discovery/` folder. Once it's no longer needed it's deleted rather than kept.
- **Why:** it contains a real person's resume and a live session.
- **Trade-off:** none for the product.
- **Outcome:** nothing from `discovery/` will be committed.
  - Cleanup on 2026-12-19 deleted the screenshots, page dumps and the saved login session.
  - Only `sample_resume.pdf` remains, as the test input for the rewrite step.
  - The owner's original Overleaf file (`templates/resume/main.tex`) was also deleted. It held personal contact details and isn't used by the code. Its layout lives on in `overleaf.tex.j2`, which has no personal data.

### 3.4 Resumes are not kept on OpenAI's side (Engineering, 2026-12-18)
- **Decision:** rewrite requests are sent with `store=False`.
- **Why:** resumes contain personal information, so OpenAI shouldn't keep them longer than needed.
- **Trade-off:** past requests can't be inspected in OpenAI's dashboard.
- **Outcome:** in place in `worker/pipeline/rewrite.py`.

### 3.5 Send the AI only what it rewrites (Owner, 2026-12-19)
- **Decision:** the resume is split into sections before the AI call. Only the summary, work experience and projects are sent. The header (name, phone, email, LinkedIn) and education never leave JobDesk.
  - If a resume's sections can't be recognized, the whole text is sent, with email addresses, phone numbers, profile links and a name-like first line removed.
- **Why:**
  - Those details aren't used anyway, because the user's profile fills them in.
  - It keeps personal data out of a third-party service.
  - It cuts the input tokens.
- **Trade-off:** depends on recognizing section headings. Unrecognized layouts use the fallback.
- **Outcome:** for the sample resume, 4,960 of 6,278 characters are sent, with none of the name, phone, email or university. Tests confirm every number in the bullets survives the clean-up, including figures like "1,200,000", "25%" and "$2.5M".

### 3.6 The public repository doesn't identify the portal (Owner, 2026-12-19)
- **Decision:** the repository stays public (unlimited GitHub Actions minutes, decision 2.2), but nothing in it names or locates the portal.
  - **Docs and code** say "the portal". The address, account-specific numbers and resume IDs were removed, and the scraper module is `worker/portal/client.py`.
  - **The name users see** in the app comes from the `SOURCE_PORTAL_NAME` setting, which lives in `web/.env` and Vercel, not in the code. Blank shows "job portal".
  - **The portal notes** (pages, fields, quirks, its address) and the sample resume stay in the local `discovery/` folder, which git ignores.
  - **Public GitHub Actions logs:** a public repository's run logs are public too. The worker asks Actions to mask each account's portal address, host name and username in its logs, and logs job IDs rather than company names.
  - **Before the first push** this was checked, because git history is permanent: anything pushed once can be found later even if deleted.
- **Why:** the owner doesn't want the portal to learn that it's being read automatically, and wants to keep the free unlimited Actions minutes of a public repository.
- **Trade-off:**
  - This hides the *repository's* link to the portal, not the *activity*. The portal's servers still see every check: a login from GitHub's cloud servers with an automated browser, every 5 minutes on weekday mornings. Anyone at the portal who looks at their logs can notice that; this change doesn't and can't prevent it.
  - The scraper code still contains the portal's page structure (tab labels, the resume link pattern), so someone who already knows the site could recognize it in a code search.
  - The portal's terms of service haven't been checked for automated access. That remains the owner's call (see 12).
  - Portal knowledge now lives only on the owner's machine. If that copy is lost, it has to be rediscovered with `python -m pipeline.run --dry-run`.
- **Outcome:** no file that would be committed contains the portal's name, address or account details (checked with a search before the first push). The app still shows the real name locally, through `web/.env`.

---

## 4. Reading the portal

### 4.1 Scrape the dashboard page with a real browser (Engineering, 2026-12-18)
- **Decision:** the worker logs in with Playwright (headless Chromium) and reads the jobs table on `/dashboard`.
- **Why:**
  - Discovery found no JSON API; the page is rendered on the server.
  - One page load holds every job for all three tabs (Latest, Not Applied, Applied), with no pagination.
  - Login is a Next.js server action, which is simplest to drive with a browser.
- **Trade-off:** if the portal changes its page, the scraper breaks. Columns are found by header name, not position, so a column reorder doesn't break it. A count mismatch raises a clear error (see 11.1).
- **Outcome:** reading all three tabs (several thousand rows) takes about 14 seconds.

### 4.2 The portal's resume ID is the job's identity (Engineering, 2026-12-18)
- **Decision:** each job's key is the number in its resume link (e.g. `/api/resume/12345` → `12345`).
- **Why:** it's the only stable, unique ID on the page.
- **Trade-off:** a job re-pushed with a new resume gets a new ID, so job URLs are also compared (see 5.3).
- **Outcome:** the database rejects a second job with the same ID for the same user.

### 4.3 Downloads reuse the browser's session (Engineering, 2026-12-19)
- **Decision:** after logging in, the worker copies the browser's session cookies and downloads resume PDFs over plain HTTP, 4 at a time.
- **Why:** Playwright objects can only be used from the thread that created them, so parallel downloads weren't possible through the browser. One-at-a-time downloads were the bottleneck (see 6.3).
- **Trade-off:** it relies on the portal's session cookie being enough for downloads, which discovery showed is true.
- **Outcome:** downloads are no longer the slow part.

### 4.4 Times are read in the user's timezone (Engineering, 2026-12-18)
- **Decision:** the browser runs in the user's profile timezone (default America/New_York) when reading "Pushed at" values like `Dec 18 09:37`. The year is inferred: a date in the future belongs to last year.
- **Why:**
  - The portal shows times in the browser's timezone and without a year.
  - GitHub's servers run on UTC, which would shift every time by 5 hours.
- **Trade-off:** none in practice. The year inference only matters around New Year.
- **Outcome:** times match what the user sees on the portal, and the dashboard's "today" counts use the same timezone.

### 4.5 Read PDF text character by character (Engineering, 2026-12-19)
- **Decision:** resume text is read character by character, line by line in reading order (PyMuPDF `rawdict`), instead of the sorted plain-text mode.
- **Why:** the portal's PDFs store "fl", "fi" and "ff" as one glyph followed by a zero-width letter. The sorted text mode dropped that letter, turning "workflows" into "workfows" and "Snowflake" into "Snowfake" (20 misspellings in the sample).
- **Trade-off:** none found.
- **Outcome:** 0 misspellings. Skills and certifications can now be copied by code without relying on the AI to fix spelling (decision 7.5).

---

## 5. Which jobs get imported

### 5.1 Import only finished resumes (Owner, 2026-12-19)
- **Decision:** a job is imported only once the portal shows its resume status as `completed`. Jobs marked `waiting` or `failed` are skipped and checked again on every run.
- **Why:**
  - The portal sometimes finishes resumes later; `waiting` and `failed` both later turn `completed`.
  - The owner wants jobs in JobDesk only when they're ready to use.
- **Trade-off:** a job whose resume never finishes on the portal never appears in JobDesk.
- **Outcome:** the dashboard shows "N jobs waiting for the portal to finish the resume" so nothing disappears silently.

### 5.2 Read Latest fully, plus today's jobs from Applied and Not Applied (Owner, 2026-12-19)
- **Decision:**
  - **Latest tab:** every row, however old.
  - **Applied and Not Applied tabs:** only rows pushed **today**, in the user's timezone.
- **Why:**
  - Users usually clear the portal's Latest tab by the end of the day, but not always. Old jobs left there are still imported.
  - A job someone marks Yes/No on the portal before JobDesk sees it leaves Latest, so it has to be found in the other tabs.
  - Limiting those tabs to today avoids importing thousands of historical jobs.
- **Trade-off:** a job pushed late in the day and decided on the portal after midnight, before any JobDesk check, would be missed. The 5-minute schedule makes this rare.
- **Outcome:** the first live run found 63 of the day's jobs (60 marked Yes and 3 marked No on the portal) that were no longer on Latest, and imported them.
  - Because JobDesk didn't exist yet when those 63 were handled on the portal, the owner had them removed on 2026-12-19, along with their PDFs. That left the 6 Latest jobs. They aren't re-imported, because the Applied/Not Applied check only looks at the current day.

### 5.3 The same job URL counts as one job; the first copy wins (Owner, 2026-12-19)
- **Decision:**
  - A job is already imported if its resume ID **or** its normalized URL matches.
  - Normalized means: lowercase domain, no `www.`, no trailing slash, no tracking parameters such as `utm_*` or `gclid`. Real parameters such as `jobId` are kept.
  - The earliest-pushed copy is kept and later copies are ignored. A copy still waiting for its resume doesn't block a finished later copy.
- **Why:** the portal sometimes pushes the same posting twice with different resumes.
- **Trade-off:**
  - A later, possibly better-tailored resume for the same job is ignored.
  - Two genuinely different jobs sharing one URL would be merged, which is unlikely.
- **Outcome:** after migrations and live runs, 69 jobs had 69 distinct URL keys. Unit tests cover the rules.

### 5.4 A new user's first run imports only the last 3 days (Owner, 2026-12-19)
- **Decision:** on an account's first check, only jobs pushed in the last 3 days are imported.
- **Why:** a new user's Latest tab may hold hundreds of old jobs, each costing an AI call.
- **Trade-off:** older unhandled jobs on Latest aren't imported for new users.
- **Outcome:** in place, and covered by unit tests.

### 5.5 Up to 3 attempts per job (Engineering, 2026-12-18)
- **Decision:** a failed download or rewrite is retried on later runs, up to 3 attempts. After that the job shows as **Failed** with a **Retry** button.
- **Why:** most failures (network errors, OpenAI hiccups) are temporary.
- **Trade-off:** a job that keeps failing takes up to 3 runs before the user sees it marked as failed.
- **Outcome:** in the first live test, two jobs failed because of a bug (see 6.4). They succeeded on the next run without any manual action.

---

## 6. Schedule and speed

### 6.1 Check weekdays: every 5 minutes until noon, then every 30 minutes until 3 PM ET (Owner, 2026-12-19)
- **Decision:** Monday to Friday, US Eastern:
  - every 5 minutes from 7:00 to 11:55
  - every 30 minutes from 12:00 to 15:00
  - no checks at weekends
- **Why:**
  - Jobs usually arrive around 7 AM ET, are sometimes delayed, and arrive before about 2 PM.
  - The owner wants jobs in JobDesk as soon as possible.
- **Trade-off:**
  - Weekend pushes wait until Monday 7 AM.
  - A job decided on the portal over the weekend is missed (see 5.2).
  - Pushes after 3 PM wait until the next weekday.
- **Outcome:** configured in `worker.yml` (comments) and to be set up on cron-job.org.

### 6.2 cron-job.org starts the runs; GitHub's own schedule is a backup (Owner and Engineering, 2026-12-19)
- **Decision:**
  - cron-job.org (free) starts the GitHub workflow through GitHub's API.
  - GitHub's built-in schedule runs hourly on weekdays as a backup.
  - Only one run happens at a time; a run that starts while another is going waits.
- **Why:**
  - GitHub's built-in schedule often starts 5–30 minutes late, which would defeat a 5-minute check.
  - GitHub also turns off schedules in repositories with no commits for 60 days.
- **Trade-off:**
  - One more free account (cron-job.org).
  - A GitHub token limited to this repository and its Actions has to be stored there.
- **Outcome:**
  - Setup instructions are at the top of `.github/workflows/worker.yml`.
  - Live since 2026-12-21, the first weekday. That day 60 runs started on time and imported 58 jobs within about 5 minutes of their arrival.
  - One run failed because of a brief outage at Supabase (a 525 error from Cloudflare). The next run recovered by itself.

### 6.3 Jobs appear one by one (Engineering, 2026-12-19)
- **Decision:**
  - Accounts are checked in parallel, 5 at a time.
  - Each account downloads 4 resumes at a time.
  - Each resume is rewritten as soon as it arrives, with 16 rewrites at once across all users.
  - Each PDF is built as soon as its rewrite finishes.
- **Why:** the first version downloaded everything, then rewrote everything. 63 jobs took 3 minutes 50 seconds before the last one appeared.
- **Trade-off:**
  - More moving parts.
  - LaTeX builds are limited to the number of CPU cores so they don't starve each other.
- **Outcome:** for 20 new jobs, the whole run took 43 seconds. The first PDF was on the dashboard 14 seconds after the job was added, and the last after 30 seconds. Estimated capacity is about 140 resumes a minute, so 10 users × 300 jobs takes about 20 minutes.

### 6.4 One database connection per thread (Engineering, 2026-12-18)
- **Decision:** each worker thread gets its own Supabase client.
- **Why:** sharing one client across threads failed with "Resource temporarily unavailable", because the HTTP/2 connection isn't thread-safe.
- **Trade-off:** a few extra connections per run.
- **Outcome:** the error disappeared. The two jobs that hit it were retried automatically.

### 6.5 Size rewrites to the OpenAI account's limits (Engineering, 2026-12-19)
- **Decision:** cap each rewrite at 6,000 output tokens (down from 16,000) and run 16 at a time (`REWRITE_WORKERS`).
- **Why:**
  - The account allows 2M tokens and 5,000 requests per minute.
  - OpenAI reserves each request's maximum output size against the per-minute limit up front.
  - Real rewrites use about 1,300 output tokens.
- **Trade-off:** an unusually long resume could hit the 6,000 cap. It would then fail with "incomplete" and be retried.
- **Outcome:** no rate-limit errors so far. Concurrency can be changed without code changes through the `REWRITE_WORKERS` variable.

---

## 7. AI rewriting

### 7.1 Use OpenAI with the owner's existing key, not Claude (Owner, 2026-12-18)
- **Decision:** the rewrite step uses the OpenAI API. The original plan was Anthropic's Claude.
- **Why:** the owner already has an OpenAI key.
- **Trade-off:** none significant. The rewrite is a simple structured task that both providers handle.
- **Outcome:** the Anthropic library was removed. The model is set by `OPENAI_MODEL`.

### 7.2 Model: `gpt-5.4-mini`, then `gpt-5.4-nano`, then `gpt-6-luna` from 2026-12-21 (Engineering 2026-12-18; Owner 2026-12-19, 2026-12-21)
- **Decision:** the model started as `gpt-5.4-mini`. On 2026-12-19 the owner switched it to `gpt-5.4-nano` after the first comparison below. On 2026-12-21 the owner switched it to **`gpt-6-luna`**, together with new rewriting rules (7.4), after a blind comparison of 11 models. Reasoning effort is `low`. Both can be changed without code changes (`OPENAI_MODEL`, `OPENAI_EFFORT`).
- **Why:** it's a low-cost model the installed library supports. Low and medium effort were compared on the same resume.
- **Trade-off:** a larger model might paraphrase slightly better, at higher cost.
- **Outcome:**
  - Low effort took about 7 seconds and about 2,200 input / 1,300 output tokens per resume.
  - Medium effort used about twice the tokens and time, and wrote worse (it slipped into first person).
  - **Real cost:** the first ~97 rewrites cost **$0.70**, about 0.7¢ each. That matches the published price for `gpt-5.4-mini`: $0.75 per 1M input and $4.50 per 1M output tokens.
  - **`gpt-5.4-nano` test (2026-12-19).** The smaller model costs $0.20 per 1M input and $1.25 per 1M output tokens. On the same resume, 3 runs each with the new trimmed request (3.5, 7.5):

    | | Mini | Nano |
    |---|---|---|
    | Numbers, bullets per role, no first person, no "Using X," openers, no employer names | all pass | all pass |
    | Copied 4-word phrases | 28–31% | 27–32% |
    | Speed per resume | about 6 s | about 6–7 s |
    | Wording | more faithful | slightly more generic; summaries sometimes add framing not in the original (e.g. "finance and retail workflows") |

  - **Cost per resume:** about 0.74¢ for mini with the old full request, about 0.56¢ for mini with the trimmed request, and about 0.15¢ for nano with the trimmed request.
  - **Model choice (Owner, 2026-12-19): nano.** It costs about 73% less with the same hard-check results, at the price of slightly more generic summaries. Going back to mini is one line (`OPENAI_MODEL=gpt-5.4-mini`).
  - **Expected cost with nano:** about $2.20 a month for one user at ~70 jobs a day, and about $32 a month for 10 users at 100 a day.
- **Second comparison (2026-12-21), after the owner found the resumes "generic and repetitive":**
  - **Measured on the first live day (58 resumes):** "Built" and "Created" opened about 200 of 1,558 bullets. 14% of bullets reused an opening verb from elsewhere in the same resume. 30 of 58 summaries used "offering".
  - **Setup:**
    - 5 real resumes, each run through 11 models: OpenAI directly, and Claude, Gemini, Kimi, DeepSeek and Mistral through OpenRouter.
    - Every model was tested with the new rules (7.4). Nano was also tested with the old rules as the baseline.
    - Automatic checks: bullets and numbers kept, repeated and generic opening verbs, repeated phrases, buzzwords, stock phrases in the summary, and copied wording. Real cost and time were also recorded.
  - **Results (averages over the 5 resumes):**

    | Setup | Per resume | Copied wording | Repeated openers | Generic openers per resume |
    |---|---|---|---|---|
    | `gpt-5.4-nano` + old rules (was live) | 0.14¢ | 41% | 15% | 7.2 |
    | `gpt-5.4-nano` + new rules | 0.15¢ | 60% | 17% | 8.4 |
    | **`gpt-6-luna` + new rules** | **0.08¢** | 22% | 9% | 0.2 |
    | `gpt-6.2-sol` + new rules | 1.4¢ | 18% | 6% | 0.6 |
    | Claude Haiku 5.5 + new rules | 0.27¢ | 10% | 0% | 0.6 |
    | Claude Sonnet 5.6 + new rules | 2.8¢ | 5% | 0% | 0.2 |

  - Every model that finished kept every bullet and every number.
  - Nano can't follow the stricter rules: it copies more, not less.
  - Kimi, DeepSeek and Mistral kept using up their whole token allowance on "thinking" and were dropped as unreliable.
  - **Blind reading by the owner:**
    - On a page showing only the summary and first job, the owner preferred the old nano setup.
    - On a page showing the whole resume, where repetition is visible, the owner preferred Claude Sonnet 5.6.
  - **Choice (Owner, 2026-12-21): `gpt-6-luna` + new rules.** It's half nano's price, and on the full-resume measurements it matches the Claude models apart from copying a little more wording. It needs no second provider. Sonnet 5.6 (about $18 per user per month) was judged too expensive.
  - **Expected cost:** about $0.55 per user per month at ~30 jobs a weekday.
- **Low or medium thinking for `gpt-6-luna` (Owner, 2026-12-21): low.**
  - After the switch, 12% of bullets in the 57 redone resumes still reused an opening verb, mostly result verbs such as "Reduced", "Cut" and "Improved".
  - **Medium thinking:** about 1% repeats on 5 test resumes, but it copied more of the original wording (31–52%, against 25–32% at low). It also costs about 0.14¢ per resume and takes about 16 s, against 0.08¢ and 9 s at low.
  - An extra "check every bullet's first word" rule didn't help at low.
  - In a blind side-by-side reading with the original resume, the owner preferred **low**: it rewords more freely, which matters more than the occasional repeated verb.

### 7.3 Structured output that matches the PDF template (Engineering, 2026-12-18)
- **Decision:** the model returns a fixed structure, enforced by OpenAI's structured outputs feature (`responses.parse` with a Pydantic model):
  - normally: summary, roles with bullets, and projects
  - when skills and certifications can't be copied by code (7.5): also skill groups and certifications
- **Why:** the template needs predictable fields. Free text would need fragile parsing.
- **Trade-off:** anything outside the structure, such as awards formatted unusually, is dropped or folded into certifications.
- **Outcome:** every live rewrite (89 so far) parsed without errors.

### 7.4 Rewriting rules (Engineering, 2026-12-18; rewritten by the owner's request 2026-12-21)
- **Third version (Owner, 2026-12-21, live from 2026-12-22):** the summary and project bullets are only **lightly edited**; the experience bullets are reworded as in the second version.
  - **Why:** the owner wanted the summary and projects to stay close to the original, while the reworded experience bullets were fine.
  - **Summary rule:** keep the original's sentences, order, length and most of its wording, and change only a few words so it isn't identical. Don't add or remove claims, tools, numbers or years. This replaces the second version's "specific to the person" summary rules.
  - **Projects rule:** keep each bullet's opening verb, structure and most of its wording. Project names and tech stay exactly as written.
  - **Extra rule:** result verbs (Reduced, Cut, Improved, Increased, Raised, Lowered, Boosted, Eliminated) may each open at most one experience bullet. Without it, splitting the rules doubled the repeated openers.
  - **Outcome (5 resumes, each version run twice; wording kept from the original):**

    | | Summary | Projects | Experience | Experience bullets reusing a verb |
    |---|---|---|---|---|
    | Second version | 4–7% | 21–26% | 17–20% | 4–9% |
    | Third version | 74–78% | 59–61% | 25–28% | 7% |

  - Cost is unchanged at about 0.08¢ per resume. Resumes imported before 2026-12-22 keep their second-version text.
- **Second version (2026-12-21):** the rules below caused the "generic and repetitive" feel and were rewritten:
  - **Sentence templates removed.** The old prompt listed sentence patterns ("`<verb> <result> by <method>`…"), and models copied them.
  - **Openers unique across the whole resume, not just one job.** No two bullets may start with the same verb, and each generic verb (built, created, developed, implemented, designed, managed…) may open at most one bullet.
  - **No repeated phrases** in more than one bullet, and a short list of banned buzzwords (leveraged, utilized, spearheaded, robust…).
  - **Summary specific to the person.** Two or three sentences that open with the person's actual specialty and name concrete strengths or a result. No opening count of years, and no stock phrases ("offering", "proven track record", "results-driven"…).
  - **Kept from version 1:** a different opening verb from the original, a different order of ideas, at most 3 copied consecutive words, every number and tool kept, no added, dropped or merged bullets.
  - An intermediate draft without that last group of rules let nano copy 80% of the wording; adding them back fixed that for the stronger models.
- **First version (2026-12-18):**
- **Decision:** the prompt requires that the model:
  - rewords every bullet with a different opening verb and sentence structure, and repeats at most 3 consecutive words apart from tool names and numbers
  - keeps every number, metric, tool and domain term exactly
  - never adds, drops or merges bullets
  - writes in plain resume style: no "I/my/we", and no "Using X," openers
  - varies sentence patterns
  - bolds 1–3 key terms per bullet
  - removes the original employer names, client names and contact details
  - restores letters lost in PDF extraction ("workfows" → "workflows")
- **Why:** each rule fixed a problem seen in testing:
  - the first version copied 91% of its wording
  - a later version wrote in first person
  - another put every bullet in the same "Improved X by doing Y" shape
- **Trade-off:** a longer prompt.
- **Outcome:**
  - Copied 4-word phrases fell from 91% to 22%. After the extraction fix (4.5) the input is spelled correctly and the model can copy a little more, so the figure is about 28–31%.
  - A "facts first" prompt variant didn't lower it further and wasn't kept.
  - All numbers and bullets were kept (7/7/4 bullets per role, 3 per project), with no first person.
  - Misspellings were fixed, including in skills ("Snowflake") and certifications ("Certified").

### 7.5 Skills and certifications are copied by code, not by the AI (Owner, 2026-12-19)
- **Decision:** the "Technical Skills" lines (`• Category: items`) and the certification lines are parsed by code and copied as they are, with trailing link labels like "| Verify" removed. The AI writes only the summary, bullets and projects. If the skills aren't in `Category: items` form, the AI handles them as before.
- **Why:** the AI was told to copy them unchanged anyway, yet they were about 20% of its output, and output is the expensive part.
- **Trade-off:** skills are never regrouped or cleaned up. They appear exactly as the portal wrote them.
- **Outcome:**
  - Output fell from about 1,300 to about 930 tokens per resume, and input from about 2,200 to about 1,700.
  - The sample's 10 skill groups and 5 certifications are copied with correct spelling.
  - The live pipeline produced the same structure.

---

## 8. Resume PDFs

### 8.1 Build PDFs with LaTeX in the worker and store them (Owner, 2026-12-18)
- **Decision:** the worker builds each resume as a PDF with LaTeX (Tectonic) and stores it. The original plan was to generate PDFs in the web app when opened.
- **Why:**
  - The owner wanted LaTeX-quality resumes.
  - Vercel's free plan can't run a LaTeX engine.
- **Trade-off:** profile changes reach existing resumes within a few minutes (the worker rebuilds them), not instantly.
- **Outcome:** saving the profile triggers a rebuild. Pending resumes show "updating…" until it's done. The test suite confirms the rebuilt PDF shows the new name and employer.

### 8.2 Decided jobs keep the PDF they were built with (Engineering, 2026-12-18)
- **Decision:** profile changes rebuild only jobs still in "To review". Applied and Not applied jobs keep their existing PDF.
- **Why:** an applied job's PDF should stay exactly what was sent.
- **Trade-off:** an old applied resume may show outdated profile details.
- **Outcome:** covered by the test suite.

### 8.3 Template: recreate the portal's resume layout, replacing the Overleaf template (Owner, 2026-12-18)
- **Decision:**
  - The active template (`templates/resume/resume.tex.j2`) recreates the layout of the portal's sample resume: US Letter, 11pt Latin Modern, centered name, one contact line, bold section titles over a rule.
  - The owner's Overleaf template is kept as `overleaf.tex.j2`.
- **Why:** the owner asked whether the template could come from a sample resume, and chose to replace the Overleaf one.
- **Trade-off:**
  - Switching back is a one-line change, but existing PDFs then need a forced rebuild (`python -m pipeline.render_jobs --force`).
  - Resumes can run past one page (nothing is cut to fit).
- **Outcome:** name, contact line and first section title sit within about 1pt of the sample's positions. A real rewritten resume came out 3 pages, the same as the original.

### 8.4 No joined-letter characters (Engineering, 2026-12-18)
- **Decision:** the font is loaded with joined letter pairs ("fi", "ff", "fl" ligatures) turned off.
- **Why:** with them on, text copied from the PDF came out as special characters ("eﬃcient"). That can confuse the screening software employers use.
- **Trade-off:** marginally less polished typography.
- **Outcome:** copying text from the PDF gives plain letters, confirmed by extracting the text.

### 8.5 All text is escaped before it reaches LaTeX (Engineering, 2026-12-18)
- **Decision:**
  - Every value is cleaned and escaped, including `% & # $ _ { } \ ~ ^`.
  - Only `**bold**` becomes formatting.
  - Characters the font can't draw (emoji, CJK) are dropped.
  - Tectonic runs in `--untrusted` mode.
- **Why:** resume text comes from AI output and user input, and unescaped LaTeX can break the build or run commands.
- **Trade-off:** non-Latin names lose those characters.
- **Outcome:** a deliberately hostile test (LaTeX commands, special characters) rendered safely as plain text.

### 8.6 How resume roles map to profile employers (Engineering, 2026-12-18)
- **Decision:**
  - The resume's *i*-th role goes under the profile's *i*-th employer.
  - The job title comes from the tailored resume unless the profile sets a title override.
  - Extra resume roles fold into the last employer, and extra employers appear without bullets.
- **Why:**
  - The portal's resumes already use the client's three employers in order.
  - The portal doesn't store job titles; they come from each tailored resume.
- **Trade-off:** if a profile's employers are in a different order from the portal's, bullets land under the wrong employer. Users should read each resume before applying.
- **Outcome:** a live resume showed the owner's employers and dates with the rewritten bullets in the right places.

---

## 9. Dashboard and profile

### 9.1 Three lists; "No" requires a reason (Owner, 2026-12-18)
- **Decision:**
  - Lists: **To review**, **Not applied** and **Applied**.
  - **Yes** moves a job to Applied.
  - **No** opens a box that won't submit until a reason is chosen; "Other" requires text.
  - **Undo** moves a job back to To review.
- **Why:** this is the owner's workflow: open the job, download the resume, apply, come back and mark the outcome.
- **Trade-off:** none.
- **Outcome:** the database itself rejects "Not applied" without a reason. Covered by the test suite.

### 9.2 Counts by push date in the user's timezone (Engineering, 2026-12-18)
- **Decision:** the dashboard cards (Pushed, Applied, Not applied, Still to review) count jobs by the portal's push time, in the user's profile timezone. A date picker shows past days.
- **Why:** "today" should mean the user's day, and a job imported late should still count on the day it was pushed.
- **Trade-off:** none.
- **Outcome:** covered by the test suite.

---

## 10. Storage and retention

### 10.1 Stay on Supabase Free, and plan when to pay (Owner, 2026-12-19)
- **Decision:** stay on the free plan for now. Move to Pro ($25/month) at about 4–5 active users, or once the history becomes something the owner can't afford to lose.
- **Why:** measured per job, the original PDF was 224 KB, the built PDF 33 KB and the database row about 7 KB. Before the changes in 10.2–10.4:
  - 1 GB of file storage would fill in about 2½ months for one user at ~70 jobs a day.
  - It would fill in about 5 days for 10 users at 100 jobs a day.
- **Trade-off:**
  - **Supabase Free has no backups.** Losing the database means losing profiles and Applied/Not applied history.
  - Free projects pause after a week of inactivity, which the weekday checks prevent.
- **Outcome:** with 10.2–10.4 in place, one user (~100–150 MB) or about three users (~300–400 MB) fit indefinitely. Ten heavy users don't.

### 10.2 Keep the original portal PDF only while its rewrite is failing (Owner, 2026-12-19: option C)
- **Decision:**
  - The original is downloaded and rewritten straight from memory; on success, nothing is stored.
  - If the rewrite fails, the original is saved so the retry has it, and deleted once a retry succeeds.
  - Each run also deletes any original still stored for a job that was rewritten successfully.
- **Why:** originals were 87% of storage, and are never needed after a successful rewrite. Profile and template changes rebuild from the saved rewritten text.
- **Trade-off:**
  - JobDesk no longer keeps its own copy of what the portal sent; open the job on the portal to see it.
  - The two alternatives were rejected:
    - **A** (store everything, delete on success) uploaded files only to delete them seconds later.
    - **B** (never store) would make retries depend on the portal still serving the file.
- **Outcome:** about 224 KB less storage per job. The worker also no longer downloads each original back from storage, which removes nearly all egress (decision 10.3).
  - Verified 2026-12-19: the first cleanup deleted the 69 originals stored before this change (15.9 MB), leaving none.
  - A forced rewrite failure (invalid model name) kept both originals and left the jobs pending with 1 attempt. The next run rewrote them from the kept files and deleted the files.

### 10.3 Rewrite from memory, not from storage (Owner, 2026-12-19)
- **Decision:** the worker rewrites from the PDF it just downloaded instead of uploading it and downloading it back.
- **Why:** each download back counted against the 5 GB/month egress limit, which 10 users × 100 jobs a day would reach.
- **Trade-off:** none.
- **Outcome:** egress from the worker is now close to zero, and each job is about a second faster.

### 10.4 Remove files of decided jobs after 7 days (Not applied) or 90 days (Applied) (Owner, 2026-12-19)
- **Decision:**
  - The built PDF and the rewritten text are removed 7 days after a job is marked Not applied, and 90 days after Applied, counted from the decision.
  - The job row stays (company, URL, dates, reason), so counts and history are unchanged.
  - "To review" jobs are never touched.
  - A job undone back to To review after its files were removed shows **Rebuild**, which downloads and rewrites it again.
- **Why:**
  - Not-applied resumes are rarely needed again.
  - Applied ones are kept for 90 days in case a recruiter calls and you need to see exactly what was sent.
- **Trade-off:**
  - After 90 days, the exact resume sent for an application is gone from JobDesk.
  - Rebuild only works while the portal still serves the original.
- **Outcome:** runs at the end of every check (`worker/pipeline/retention.py`, migration `0005`). The dashboard shows "Removed after 7 days / 90 days", and the resume link explains the removal.
  - The test suite covers this: a Not applied job decided 8 days ago loses its files, an Applied job at 30 days keeps them, the PDF is gone from storage, and Undo then Rebuild sends the job back to the worker.

### 10.5 Delete old run logs after 14 days (Engineering, 2026-12-19)
- **Decision:** each check writes one row per user to `scrape_runs`; rows older than 14 days are deleted.
- **Why:** checks every 5 minutes create about 700 rows a day at 10 users.
- **Trade-off:** run history only goes back 2 weeks.
- **Outcome:** in place.

### 10.6 Delete a deleted user's files after a 30-day grace period (Owner, 2026-12-21)
- **Decision:**
  - Deleting a user in Supabase already deletes all their database rows: login, profile, encrypted portal password, jobs and run history (`on delete cascade`). It doesn't delete their files in Storage.
  - The worker looks for Storage folders whose user no longer exists. It records each one in `deleted_users` when it first notices it, and deletes the files **30 days later**.
  - Before recording or deleting anything, it asks Supabase about each user individually. Only a clear "user not found" counts. Any other answer, or an empty user list, leaves the files alone.
- **Why:**
  - The built PDFs contain the person's name, contact details, employers and education, so they shouldn't stay forever.
  - The 30 days are a safety net. If a user is deleted by mistake, their PDFs can still be downloaded from Storage → `resumes` → the folder named with their user ID.
- **Trade-off:**
  - Personal data stays for about a month after deletion.
  - The clock starts when the worker *notices* the deletion. Checks only run on weekdays, so a Friday-evening deletion starts counting on Monday.
  - Only the PDFs can be recovered. The job list, profile and decisions are gone the moment the user is deleted, because the free Supabase plan has no backups.
- **Outcome:**
  - Runs at the end of every check (`purge_deleted_users` in `worker/pipeline/retention.py`, migration `0006`). It never fails a run.
  - Until migration `0006` is applied, it logs a warning and does nothing.
  - On 2026-12-21, 14 folders of leftover test PDFs (116 files, about 3 MB) were deleted by hand. The end-to-end test now deletes its own files before deleting its temporary user.

---

## 11. Failure handling and monitoring

### 11.1 Fail loudly when the portal changes (Engineering, 2026-12-18)
- **Decision:** if a tab says it has N jobs but no rows can be read, or login lands back on the login page, the check fails with a specific message.
- **Why:** a silent "0 new jobs" after a portal redesign would look like a quiet day.
- **Trade-off:** none.
- **Outcome:** the messages appear in the dashboard banner (11.2) and in the run log.

### 11.2 Show failures on the dashboard; no email alerts (Owner, 2026-12-19)
- **Decision:**
  - When a check fails, the affected user sees a red banner on their dashboard. A login failure links to Settings; other failures say the next check will retry.
  - The GitHub run itself doesn't fail.
  - A status line shows the last check time and how many jobs are waiting for the portal.
- **Why:** with checks every 5 minutes, failing the GitHub run would email the owner about 12 times an hour during a portal outage. Each user also needs to know about their own login problems.
- **Trade-off:** nobody is alerted outside the app. A problem is only noticed when someone opens JobDesk.
- **Outcome:** the banner, the Settings link, the banner clearing after a good check and the status line are all covered by the test suite.

---

## 12. Open items
- **Renew the GitHub tokens** (cron-job.org and Vercel) before they expire. When one expires, checks stop starting on time or profile saves stop triggering a rebuild, with no error shown in the app.
- **Revisit the Supabase plan** at about 4–5 active users (see 10.1).
- **Check the portal's terms of service** on automated access, and consider reusing the login session between checks to cut the number of logins (see 3.6).
- **Spot-check `gpt-6-luna`'s wording** for the first week, especially whether it overstates what the original said (it once turned "contributed to" into "streamlined"). The fallback is `OPENAI_MODEL=gpt-6.2-sol`, at about $9 per user per month (see 7.2).
