"""The scheduled job: copy new jobs from the source portal, rewrite their resumes, build the PDFs.

Started every 5 minutes on weekday mornings by cron-job.org (see .github/workflows/worker.yml).
Each run, for every active connected account (or one, with --user):

  1. Scrape (accounts in parallel): log in to the portal and read
       - the Latest tab (every row, however old), and
       - the Applied and Not Applied tabs, rows pushed *today* only (jobs someone already marked Yes/No on
         the portal before we saw them).
     A row is new unless its resume id or its normalized job URL is already in JobDesk (first copy wins).
     Only rows whose resume is "completed" are taken; the rest are counted as waiting and checked again
     next run. On an account's first run, only jobs pushed in the last 3 days are taken.
     New jobs are added as "To review" (decisions on the portal are not copied), and their original
     resume PDFs are downloaded (kept in memory only).
  2. Rewrite (all accounts together, REWRITE_WORKERS at a time) and build each PDF. Each job starts the moment
     its original PDF is downloaded, so jobs show up on the dashboard one by one within seconds.
     The original is saved to storage only if the rewrite fails (for the retry), and deleted once it succeeds.
  3. Record the result: a scrape_runs row, and on the account: last_checked_at, last_error (shown as a
     banner on the dashboard), jobs_waiting.
  4. Retention (pipeline/retention.py): remove files of jobs decided long enough ago.

  python -m pipeline.run [--user USER_ID] [--limit N] [--dry-run]

--dry-run logs in and prints which jobs would be added; nothing is written anywhere.
--limit N adds at most N new jobs per account (for testing).
"""

import argparse
import logging
import os
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from portal import PortalError, PortalJob, PortalSession

from .crypto import decrypt_secret
from .db import ORIGINAL_BUCKET, db, upload_pdf
from .render_jobs import render_job, render_user
from .retention import cleanup, purge_deleted_users
from .rewrite import RewriteError, extract_text, rewrite
from .urls import url_key

log = logging.getLogger("run")
MAX_ATTEMPTS = 3
FIRST_RUN_DAYS = 3
RUN_LOG_DAYS = 14
SCRAPE_WORKERS = 5  # accounts scraped at the same time
DOWNLOAD_WORKERS = 4  # resume downloads at the same time, per account (be gentle with the portal)
REWRITE_WORKERS = int(os.environ.get("REWRITE_WORKERS", "16"))  # OpenAI calls at the same time
_render_slots = threading.BoundedSemaphore(max(2, os.cpu_count() or 2))  # LaTeX is CPU-bound


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class AccountRun:
    account: dict
    profile: dict
    run_id: int | None = None
    ok: bool = True
    notes: list[str] = field(default_factory=list)
    seen: int = 0
    new: int = 0
    waiting: int = 0
    failed: int = 0
    processed: int = 0
    download_failed: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def count(self, name: str) -> None:
        with self.lock:
            setattr(self, name, getattr(self, name) + 1)

    @property
    def uid(self) -> str:
        return self.account["user_id"]


# ---------- deciding what is new (pure, see tests) ----------

def select_new(scraped: list[PortalJob], known_ids: set[str], known_keys: set[str], today, cutoff: datetime | None):
    """→ (jobs to add, number still waiting for a resume). Rules in the module docstring."""
    candidates = [
        j for j in scraped
        if (j.tab == "latest" or j.pushed_at.date() == today) and (cutoff is None or j.pushed_at >= cutoff)
    ]
    candidates.sort(key=lambda j: (j.pushed_at, j.tab != "latest"))  # earliest first: the first copy wins
    ids, keys = set(known_ids), set(known_keys)
    new, waiting = [], 0
    for j in candidates:
        key = url_key(j.job_url)
        if (j.source_job_id and j.source_job_id in ids) or key in keys:
            continue
        if not j.resume_ready:
            waiting += 1
            continue
        new.append(j)
        ids.add(j.source_job_id)
        keys.add(key)
    return new, waiting


def _known(uid: str, column: str, values: list[str]) -> set[str]:
    found: set[str] = set()
    values = sorted(set(v for v in values if v))
    for i in range(0, len(values), 50):  # keep the request URL short
        rows = db().table("jobs").select(column).eq("user_id", uid).in_(column, values[i:i + 50]).execute().data
        found |= {r[column] for r in rows}
    return found


def _backfill_url_keys(uid: str) -> None:
    rows = db().table("jobs").select("id, job_url").eq("user_id", uid).is_("job_url_key", "null").limit(1000).execute().data
    for r in rows:
        db().table("jobs").update({"job_url_key": url_key(r["job_url"])}).eq("id", r["id"]).execute()


# ---------- step 1: scrape one account ----------

def _fail(job: dict, message: str) -> bool:
    """Record a failed attempt; the job is marked failed once it runs out of attempts."""
    attempts = job["processing_attempts"] + 1
    db().table("jobs").update({
        "processing_attempts": attempts,
        "processing_error": message[:1000],
        "processing_status": "failed" if attempts >= MAX_ATTEMPTS else "pending",
    }).eq("id", job["id"]).execute()
    log.warning("job %s: %s", job["id"], message)  # no company names: CI logs are public
    return False


def scrape_account(r: AccountRun, limit: int | None, dry_run: bool, on_ready=None) -> None:
    uid, account = r.uid, r.account
    tz = ZoneInfo(r.profile.get("timezone") or "America/New_York")
    today = datetime.now(tz).date()
    cutoff = _now() - timedelta(days=FIRST_RUN_DAYS) if not account.get("last_scraped_at") else None
    if not dry_run:
        _backfill_url_keys(uid)

    password = decrypt_secret(account["portal_password_enc"])
    with PortalSession(account["portal_url"], account["portal_username"], password, str(tz)) as portal:
        scraped = [j for tab in ("latest", "not_applied", "applied") for j in portal.tab_jobs(tab)]
        latest = [j for j in scraped if j.tab == "latest"]
        r.seen = len(latest)
        known_ids = _known(uid, "source_job_id", [j.source_job_id for j in scraped if j.tab == "latest" or j.pushed_at.date() == today])
        known_keys = _known(uid, "job_url_key", [url_key(j.job_url) for j in scraped if j.tab == "latest" or j.pushed_at.date() == today])
        new, r.waiting = select_new(scraped, known_ids, known_keys, today, cutoff)
        if limit is not None:
            new = new[:limit]

        if dry_run:
            print(f"\nuser {uid}: Latest {len(latest)}, Not Applied {sum(j.tab == 'not_applied' for j in scraped)}, "
                  f"Applied {sum(j.tab == 'applied' for j in scraped)} (today {today}, first run: {cutoff is not None})")
            for j in new:
                print(f"  NEW {j.tab:<11} {j.source_job_id:>7} {j.pushed_at:%m-%d %H:%M} {j.company[:40]:<40} {j.work_location[:20]}")
            print(f"  {len(new)} would be added, {r.waiting} waiting for a resume, "
                  f"{len(known_ids)} by id / {len(known_keys)} by URL already in JobDesk")
            return

        if new:
            db().table("jobs").upsert([{
                "user_id": uid, "source_job_id": j.source_job_id, "company": j.company, "job_url": j.job_url,
                "job_url_key": url_key(j.job_url), "category": j.category or None, "work_location": j.work_location,
                "pushed_at": j.pushed_at.isoformat(),
            } for j in new], on_conflict="user_id,source_job_id", ignore_duplicates=True).execute()
        r.new = len(new)
        r.notes.append(f"Latest {r.seen}, new {r.new}" + (f", waiting for resume {r.waiting}" if r.waiting else ""))

        # Download originals for every job that still needs one (added now, a download failed earlier, or a
        # removed resume the user asked to rebuild). They stay in memory; see _process.
        missing = (
            db().table("jobs").select("id, source_job_id, company, processing_attempts")
            .eq("user_id", uid).eq("processing_status", "pending").is_("original_resume_path", "null").execute().data
        )
        portal.cookies_snapshot()

        def fetch(job: dict) -> None:
            try:
                pdf = portal.download_resume(job["source_job_id"])
            except Exception as e:
                r.count("download_failed")
                _fail(job, f"download: {e}")
                return
            if on_ready:  # start rewriting right away
                on_ready({**job, "user_id": uid, "original_resume_path": None}, r, pdf)

        with ThreadPoolExecutor(DOWNLOAD_WORKERS) as pool:
            list(pool.map(fetch, missing))
        if r.download_failed:
            r.notes.append(f"{r.download_failed} downloads failed")


def _scrape_safely(r: AccountRun, limit: int | None, dry_run: bool, on_ready=None) -> None:
    try:
        scrape_account(r, limit, dry_run, on_ready)
    except PortalError as e:
        r.ok = False
        r.notes.append(str(e))
    except Exception as e:
        r.ok = False
        r.notes.append(f"check crashed: {type(e).__name__}: {e}")
        log.error("user %s:\n%s", r.uid, traceback.format_exc())


# ---------- step 2: rewrite + build ----------

def _keep_original(job: dict, pdf: bytes) -> None:
    """Save the original after a failed rewrite, so the retry doesn't depend on the portal."""
    path = f"{job['user_id']}/{job['id']}.pdf"
    try:
        upload_pdf(path, pdf, ORIGINAL_BUCKET)
        db().table("jobs").update({"original_resume_path": path}).eq("id", job["id"]).execute()
    except Exception as e:  # the retry will download it from the portal again
        log.warning("job %s: could not keep original: %s", job["id"], e)


def _process(job: dict, run: AccountRun, pdf: bytes | None = None) -> None:
    """Original PDF (just downloaded, or kept from a failed attempt) → rewritten content → PDF on the dashboard."""
    stored = job.get("original_resume_path")
    try:
        if pdf is None:
            pdf = db().storage.from_(ORIGINAL_BUCKET).download(stored)
        content = rewrite(extract_text(pdf))
    except Exception as e:  # rewrite refused/incomplete, or network/API errors: try again next run
        run.count("failed")
        if pdf is not None and not stored:
            _keep_original(job, pdf)
        _fail(job, f"rewrite: {e}" if isinstance(e, RewriteError) else f"{type(e).__name__}: {e}")
        return
    db().table("jobs").update({
        "resume_content": content, "processing_status": "ready", "processing_error": None,
        "processing_attempts": job["processing_attempts"] + 1, "original_resume_path": None,
    }).eq("id", job["id"]).execute()
    if stored:  # the original was only kept for this retry
        try:
            db().storage.from_(ORIGINAL_BUCKET).remove([stored])
        except Exception as e:  # retention.py removes leftovers
            log.warning("job %s: could not delete kept original: %s", job["id"], e)
    run.count("processed")
    with _render_slots:
        if not render_job({**job, "resume_content": content}, run.profile):
            run.count("failed")


class Rewriter:
    """Rewrites jobs as they become ready; a job is never processed twice in one run."""

    def __init__(self) -> None:
        self.pool = ThreadPoolExecutor(REWRITE_WORKERS)
        self.started: set[str] = set()
        self.lock = threading.Lock()

    def submit(self, job: dict, run: AccountRun, pdf: bytes | None = None) -> None:
        with self.lock:
            if job["id"] in self.started:
                return
            self.started.add(job["id"])
        self.pool.submit(self._safe, job, run, pdf)

    @staticmethod
    def _safe(job: dict, run: AccountRun, pdf: bytes | None) -> None:
        try:
            _process(job, run, pdf)
        except Exception:  # e.g. the database update itself failed; the job stays pending for next run
            run.count("failed")
            log.error("job %s:\n%s", job["id"], traceback.format_exc())

    def leftovers(self, runs: list[AccountRun]) -> None:
        """Jobs whose earlier rewrite failed (original kept in storage), even if this check failed."""
        by_user = {r.uid: r for r in runs}
        todo = (
            db().table("jobs").select("id, user_id, company, original_resume_path, processing_attempts")
            .in_("user_id", list(by_user)).eq("processing_status", "pending").not_.is_("original_resume_path", "null")
            .lt("processing_attempts", MAX_ATTEMPTS).order("pushed_at").execute().data
        )
        for job in todo:
            self.submit(job, by_user[job["user_id"]])

    def wait(self) -> None:
        self.pool.shutdown(wait=True)


# ---------- step 3: record ----------

def finish(r: AccountRun) -> None:
    try:  # profile changes since the last build, and the preview
        rendered, render_failed = render_user(r.profile)
        r.failed += render_failed
        if rendered:
            r.notes.append(f"rebuilt {rendered} PDFs")
    except Exception as e:
        r.notes.append(f"PDF rebuild crashed: {type(e).__name__}: {e}")
    if r.processed:
        r.notes.append(f"processed {r.processed} resumes")
    if r.failed:
        r.notes.append(f"{r.failed} job steps failed (retried next run, up to {MAX_ATTEMPTS} tries)")
    summary = "; ".join(r.notes)
    log.info("user %s: %s", r.uid, summary)
    now = _now().isoformat()
    db().table("scrape_runs").update({
        "finished_at": now, "ok": r.ok, "log": summary[:4000], "jobs_seen": r.seen, "jobs_new": r.new,
        "jobs_failed": r.failed + r.download_failed, "jobs_waiting": r.waiting,
    }).eq("id", r.run_id).execute()
    update = {"last_checked_at": now, "last_error": None if r.ok else summary[:1000]}
    if r.ok:
        update |= {"last_scraped_at": now, "jobs_waiting": r.waiting}
    db().table("source_accounts").update(update).eq("user_id", r.uid).execute()


def _mask_in_ci(accounts: list[dict]) -> None:
    """GitHub Actions logs of a public repository are public. Ask Actions to hide each portal's address and
    username wherever they appear (error messages, tracebacks). The mask commands themselves aren't shown."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    from urllib.parse import urlparse
    values = set()
    for a in accounts:
        host = urlparse(a.get("portal_url") or "").hostname or ""
        values |= {a.get("portal_url") or "", host, host.split(".")[0], a.get("portal_username") or ""}
    for v in sorted(v for v in values if len(v) >= 4):
        print(f"::add-mask::{v}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", help="only this user id")
    parser.add_argument("--limit", type=int, help="add at most N new jobs per account")
    parser.add_argument("--dry-run", action="store_true", help="only show what would be added")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    for name in ("httpx", "httpx2", "openai"):
        logging.getLogger(name).setLevel(logging.WARNING)

    q = db().table("source_accounts").select("*").eq("is_active", True)
    if args.user:
        q = q.eq("user_id", args.user)
    accounts = q.execute().data
    _mask_in_ci(accounts)
    if not accounts:
        log.info("no active connected accounts")
        if not args.dry_run and not args.user:
            _purge_deleted()
        return
    profiles = {p["user_id"]: p for p in db().table("profiles").select("*").in_("user_id", [a["user_id"] for a in accounts]).execute().data}
    runs = [AccountRun(a, profiles.get(a["user_id"]) or {"user_id": a["user_id"]}) for a in accounts]
    if not args.dry_run:
        for r in runs:
            r.run_id = db().table("scrape_runs").insert({"user_id": r.uid}).execute().data[0]["id"]

    if args.dry_run:
        with ThreadPoolExecutor(SCRAPE_WORKERS) as pool:
            list(pool.map(lambda r: _scrape_safely(r, args.limit, True), runs))
        for r in runs:
            if not r.ok:
                print(f"user {r.uid}: FAILED: {'; '.join(r.notes)}")
        return

    rewriter = Rewriter()
    with ThreadPoolExecutor(SCRAPE_WORKERS) as pool:
        list(pool.map(lambda r: _scrape_safely(r, args.limit, False, rewriter.submit), runs))
    rewriter.leftovers(runs)
    rewriter.wait()
    for r in runs:
        finish(r)
    try:
        cleanup([r.uid for r in runs])
    except Exception:
        log.error("retention cleanup failed:\n%s", traceback.format_exc())
    if not args.user:
        _purge_deleted()
    db().table("scrape_runs").delete().lt("started_at", (_now() - timedelta(days=RUN_LOG_DAYS)).isoformat()).execute()


def _purge_deleted() -> None:
    """Files of deleted users (docs/DECISIONS.md 10.6). Never fails the run."""
    try:
        purge_deleted_users()
    except Exception:
        log.error("deleted-user cleanup failed:\n%s", traceback.format_exc())


if __name__ == "__main__":
    main()
