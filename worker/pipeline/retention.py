"""Keep storage inside Supabase's free plan (1 GB files). See docs/DECISIONS.md, "Storage and retention".

  - Built PDF + rewritten text are removed 7 days after "Not applied" and 90 days after "Applied"
    (counted from the decision). The job row stays: company, URL, dates, reason, so counts and history
    are unchanged. Undo + Rebuild in the dashboard makes the worker download and rewrite it again.
  - "To review" jobs are never touched.
  - Original portal PDFs are only kept while a job's rewrite is failing; any left on a successfully
    rewritten or cleaned-up job are deleted.

Runs at the end of every pipeline.run; can also be run alone:
  python -m pipeline.retention [--user USER_ID] [--dry-run]
"""

import argparse
import logging
from datetime import datetime, timedelta, timezone

from .db import ORIGINAL_BUCKET, RESUME_BUCKET, db

log = logging.getLogger("retention")
KEEP_DAYS = {"not_applied": 7, "applied": 90}
BATCH = 500


def _remove(bucket: str, paths: list[str]) -> None:
    for i in range(0, len(paths), 100):
        db().storage.from_(bucket).remove(paths[i:i + 100])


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


if __name__ == "__main__":
    main()
