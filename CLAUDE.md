# JobDesk: notes for Claude

JobDesk copies new jobs and their tailored resumes from a job-feed portal, rewrites each resume with an AI model, fills in the user's own details, builds a PDF, and tracks Applied / Not applied with a reason. Several users, each with their own login, profile and portal account. It runs on free tiers except the AI calls.

**Read before changing anything:**
1. `README.md`: layout, setup, commands, how the parts behave.
2. `docs/DECISIONS.md`: every product and engineering decision, with reasons, trade-offs, measured outcomes, and the open items at the end. Most "why is it like this?" questions are answered there. Add an entry for each new decision, in the same format.
3. `CLAUDE.local.md`: private, git-ignored, only on the owner's machine. It names the portal and lists the accounts, services, URLs and token dates. If it's missing, ask the owner for it rather than guessing.
4. `discovery/NOTES.md`: private, git-ignored. How the portal's pages work, for scraper changes.

## How it runs

| Part | Where | What |
|---|---|---|
| `web/` | Vercel (Hobby), project root `web/` | Next.js 16 app: login, dashboard, profile, settings, resume links |
| `worker/` | GitHub Actions, `.github/workflows/worker.yml` | Python 3.13: Playwright scrape → OpenAI rewrite → LaTeX (Tectonic) PDF → retention cleanup |
| Database, logins, files | Supabase (free) | Postgres with row-level security, Auth, Storage buckets `resumes` and `original-resumes` |
| Schedule | cron-job.org → GitHub API | Weekdays ET: every 5 min 07:00–11:55, every 30 min 12:00–15:30. GitHub's own hourly cron is only a backup. |
| AI | OpenAI | `gpt-6-luna`, reasoning effort `low` (decisions 7.2, 7.4) |

Database changes are SQL files in `supabase/migrations/`, numbered. The owner runs each new one in the Supabase SQL Editor. Write migrations so the worker still works, or skips with a warning, if a migration hasn't been run yet.

## Rules that must not be broken

**The repository is public and must not identify the portal** (decision 3.6).
- Never commit the portal's name, address or host. That also covers resume IDs, account numbers, user IDs, company names from the feed, and anyone's personal data.
- Write "the portal" in code, docs and commit messages. The UI name comes from the `SOURCE_PORTAL_NAME` environment variable.
- Before every commit, check what's staged:
  ```bash
  git diff --cached | grep -icF "$(grep '^SOURCE_PORTAL_NAME=' web/.env | cut -d= -f2)"   # must print 0
  ```
  Also look for the portal's host from `CLAUDE.local.md`.
- Worker logs are public: they mask portal URLs and usernames in CI and log job IDs, never company names. Keep it that way.

**Secrets:**
- Keys live only in `web/.env`, `worker/.env` (both git-ignored), GitHub Secrets and Vercel's environment variables.
- Never ask the owner to paste a key into the chat. Ask them to put it in the file or the dashboard themselves.
- `CRED_ENCRYPTION_KEY` must never change: it decrypts every saved portal password.

**The portal is read-only.**
- The worker never clicks Yes/No or changes anything on the portal. Decisions are never synced in either direction.
- Don't help disguise the scraper's traffic. The owner knows the portal can see the logins.

**Real people's data:** downloaded resumes and test rewrites contain real people's details. Keep them in the session scratch folder only, and delete them when the task is done.

## How the owner likes to work

- **Git:**
  - Commit or push only when asked.
  - Work on a branch and open a pull request. The owner merges it.
  - Commits use the GitHub noreply address, already set in this repo's local git config. Don't use a personal email.
  - End commit messages with the attribution line the session gives you.
- **Money:** the owner is cost-conscious.
  - Before any paid API test run, say roughly what it will cost and get a yes.
  - Report what it actually cost afterwards.
- **AI quality decisions:**
  - Compare setups with a blind side-by-side page of **whole resumes**. A page showing one job hid the repetition problem and misled an earlier comparison.
  - Show the original alongside when wording is the question, and let the owner pick.
  - Don't switch AI provider or model without asking. OpenRouter and Claude were tested and turned down on cost (7.2).
- **Explanations:** plain language with concrete numbers. Before deleting data or doing anything that can't be undone, confirm and say exactly what will be removed.

## Commands

```bash
# web app (http://localhost:3000)
cd web && npm install && npm run dev

# worker (run in worker/; venv at worker/.venv)
.venv/bin/python -m pipeline.run --dry-run       # log in, show what would be imported; writes nothing
.venv/bin/python -m pipeline.run                 # import, rewrite, build PDFs, clean up
.venv/bin/python -m pipeline.rewrite file.pdf    # rewrite one resume and print it (costs ~0.08¢)
.venv/bin/python -m pipeline.render_jobs --force # rebuild pending PDFs after a template change
.venv/bin/python -m pipeline.retention --dry-run # what the retention rules would remove

# tests (create temporary users in the Supabase project from web/.env, then delete them and their files)
worker/.venv/bin/python tests/e2e.py [--app https://…]          # 36 browser checks; needs the app running
cd web && npx tsx --tsconfig tsconfig.json scripts/rls-check.ts  # 25 access-rule checks

# GitHub
gh run list -R <repo> --workflow worker.yml --limit 20
gh workflow run worker.yml -R <repo> -f task=run                 # start a worker run now
```

## Coming back after a long break: check before building

Work down this list and report to the owner before changing code.

1. **Is it still running?**
   - `gh run list` on `worker.yml`: are weekday runs happening and succeeding? Failures show in the run log.
   - Per-user scrape problems show as a red banner on the dashboard, and in `source_accounts.last_error` and `last_checked_at`.
2. **Tokens:**
   - The cron-job.org token and Vercel's `GITHUB_DISPATCH_TOKEN` expire. The dates are in `CLAUDE.local.md`.
   - An expired cron-job.org token means runs fall back to GitHub's hourly backup.
   - An expired Vercel token means profile saves stop triggering a rebuild, silently.
3. **GitHub:**
   - GitHub turns off a repo's *own* scheduled workflows after 60 days without commits. The cron-job.org starts aren't affected.
   - Bump `actions/checkout`, `setup-python` and `cache` if the run log warns about Node versions.
4. **The portal:** run `python -m pipeline.run --dry-run`. If it fails, the portal's layout or login probably changed; see `discovery/NOTES.md` and `worker/portal/client.py`.
5. **AI:**
   - Check that `gpt-6-luna` still exists (`openai.OpenAI().models.list()`) and what it costs now.
   - If it's retired, run a small blind comparison before picking a replacement (see "How the owner likes to work").
6. **Free tiers:**
   - Supabase storage use against 1 GB. Retention keeps it low; plan for Pro at about 4–5 active users (10.1).
   - Check Supabase's and Vercel's free-plan terms, which have changed before.
7. **Dependencies:** `npm outdated` in `web/`, `pip list --outdated` in the worker venv, then run both test suites before and after any upgrade.
8. **Open items:** the "Open items" list at the end of `docs/DECISIONS.md`.
