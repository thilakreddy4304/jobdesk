"""Keep storage inside Supabase's free plan (1 GB files). See docs/DECISIONS.md, "Storage and retention".

  - Built PDF + rewritten text are removed 7 days after "Not applied" and 90 days after "Applied"
    (counted from the decision). The job row stays: company, URL, dates, reason, so counts and history
    are unchanged. Undo + Rebuild in the dashboard makes the worker download and rewrite it again.
  - "To review" jobs are never touched.
  - Original portal PDFs are only kept while a job's rewrite is failing; any left on a successfully
    rewritten or cleaned-up job are deleted.
  - Files of deleted users (whose database rows are already gone) are deleted 30 days after the worker
    first notices them, so a mistaken deletion can still be undone by downloading the PDFs from Storage.

Runs at the end of every pipeline.run; can also be run alone:
  python -m pipeline.retention [--user USER_ID] [--dry-run]
"""

import argparse
import logging
import re
from datetime import datetime, timedelta, timezone

from postgrest.exceptions import APIError
from supabase_auth.errors import AuthApiError

from .db import ORIGINAL_BUCKET, RESUME_BUCKET, db, ts

log = logging.getLogger("retention")
KEEP_DAYS = {"not_applied": 7, "applied": 90}
DELETED_GRACE_DAYS = 30
BATCH = 500
PAGE = 1000
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _remove(bucket: str, paths: list[str]) -> None:
    for i in range(0, len(paths), 100):
        db().storage.from_(bucket).remove(paths[i:i + 100])


def _list(bucket: str, prefix: str = "") -> list[dict]:
    """Every entry directly under prefix (Storage lists at most PAGE at a time)."""
    out: list[dict] = []
    while True:
        page = db().storage.from_(bucket).list(prefix, {"limit": PAGE, "offset": len(out)})
        out += page
        if len(page) < PAGE:
            return out


def _user_folders(bucket: str) -> set[str]:
    """Top-level folders named like a user id (files are stored as <user_id>/<job_id>.pdf)."""
    return {o["name"] for o in _list(bucket) if o.get("id") is None and _UUID.match(o["name"])}


def _existing_users() -> set[str]:
    ids: set[str] = set()
    page = 1
    while True:
        batch = db().auth.admin.list_users(page=page, per_page=PAGE)
        ids |= {u.id for u in batch}
        if len(batch) < PAGE:
            return ids
        page += 1


def _confirmed_gone(user_id: str) -> bool:
    """True only when Supabase says this user does not exist. Any other answer keeps the files."""
    try:
        db().auth.admin.get_user_by_id(user_id)
        return False
    except AuthApiError as e:
        return e.status == 404 and e.code == "user_not_found"


def _remove_folder(bucket: str, user_id: str) -> int:
    paths = [f"{user_id}/{o['name']}" for o in _list(bucket, user_id) if o.get("id") is not None]
    _remove(bucket, paths)
    return len(paths)


def purge_deleted_users(dry_run: bool = False, grace_days: int = DELETED_GRACE_DAYS) -> dict:
    """Delete Storage files of users that no longer exist, grace_days after they were first noticed."""
    buckets = (RESUME_BUCKET, ORIGINAL_BUCKET)
    folders = {b: _user_folders(b) for b in buckets}
    candidates = set().union(*folders.values())
    counts = {"waiting": 0, "removed_users": 0, "removed_files": 0}
    if not candidates:
        return counts
    existing = _existing_users()
    if not existing:  # never read "no users" as "everyone was deleted"
        log.warning("user list came back empty; skipping deleted-user cleanup")
        return counts
    gone = sorted(u for u in candidates - existing if _confirmed_gone(u))
    if not gone:
        return counts

    now = datetime.now(timezone.utc)
    try:
        rows = db().table("deleted_users").select("user_id, noticed_at").in_("user_id", gone).execute().data
    except APIError as e:
        log.warning("deleted-user cleanup skipped: table deleted_users missing? Run supabase/migrations/0006_deleted_users.sql (%s)", e.code)
        return counts
    noticed = {r["user_id"]: ts(r["noticed_at"]) for r in rows}
    new = [u for u in gone if u not in noticed]
    if new and not dry_run:
        db().table("deleted_users").upsert([{"user_id": u} for u in new], ignore_duplicates=True).execute()

    due = [u for u in gone if u in noticed and noticed[u] <= now - timedelta(days=grace_days)]
    counts["waiting"] = len(gone) - len(due)
    for user_id in due:
        if not dry_run:
            counts["removed_files"] += sum(_remove_folder(b, user_id) for b in buckets if user_id in folders[b])
            db().table("deleted_users").update({"files_removed_at": now.isoformat()}).eq("user_id", user_id).execute()
        counts["removed_users"] += 1
    if new or due:
        log.info("deleted users: %d newly noticed, %d waiting out the %d-day grace period, %s files of %d",
                 len(new), counts["waiting"], grace_days, "would remove" if dry_run else f"removed {counts['removed_files']}",
                 counts["removed_users"])
    return counts


def cleanup(user_ids: list[str] | None = None, dry_run: bool = False) -> dict:
    now = datetime.now(timezone.utc)
    counts = {}

    def scoped(q):
        return q.in_("user_id", user_ids) if user_ids is not None else q

    for status, days in KEEP_DAYS.items():
        rows = scoped(
            db().table("jobs").select("id, resume_pdf_path, original_resume_path")
            .eq("apply_status", status).lt("decided_at", (now - timedelta(days=days)).isoformat())
            .is_("files_removed_at", "null")
        ).limit(BATCH).execute().data
        counts[status] = len(rows)
        if dry_run or not rows:
            continue
        _remove(RESUME_BUCKET, [r["resume_pdf_path"] for r in rows if r["resume_pdf_path"]])
        _remove(ORIGINAL_BUCKET, [r["original_resume_path"] for r in rows if r["original_resume_path"]])
        db().table("jobs").update({
            "resume_pdf_path": None, "resume_content": None, "original_resume_path": None,
            "rendered_at": None, "render_error": None, "files_removed_at": now.isoformat(),
        }).in_("id", [r["id"] for r in rows]).execute()

    # Originals still stored for jobs that no longer need them (rewrite succeeded)
    rows = scoped(
        db().table("jobs").select("id, original_resume_path")
        .eq("processing_status", "ready").not_.is_("original_resume_path", "null")
    ).limit(BATCH).execute().data
    counts["originals"] = len(rows)
    if rows and not dry_run:
        _remove(ORIGINAL_BUCKET, [r["original_resume_path"] for r in rows])
        db().table("jobs").update({"original_resume_path": None}).in_("id", [r["id"] for r in rows]).execute()

    if any(counts.values()):
        log.info("%s files of %d not-applied and %d applied jobs; %d stored originals",
                 "would remove" if dry_run else "removed", counts["not_applied"], counts["applied"], counts["originals"])
    return counts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", help="only this user id")
    parser.add_argument("--dry-run", action="store_true", help="only count what would be removed")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for name in ("httpx", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    print(cleanup([args.user] if args.user else None, args.dry_run))
    if not args.user:  # deleted users are swept across the whole project, never for one user
        print(purge_deleted_users(args.dry_run))


if __name__ == "__main__":
    main()
